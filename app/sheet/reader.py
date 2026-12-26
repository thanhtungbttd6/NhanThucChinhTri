"""Đọc phiếu trả lời từ ảnh chụp: tìm khung, nắn phẳng, đo độ đen, đọc mã phiếu."""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import pypdfium2

from app.sheet import layout as sl

PX = 8  # số điểm ảnh trên 1 mm sau khi nắn phẳng
PAD = 2  # mm viền giữ lại quanh khung
MAX_SIDE = 3000
DARK = 150  # sau khi khử bóng, nhỏ hơn mức này là có mực

# Khe trắng hẹp hơn 0,6 mm giữa các nét bút bi được coi là đã tô.
_STROKE_GAP = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))


@dataclass(frozen=True)
class SheetScan:
    layout: sl.SheetLayout
    code: str  # rỗng nếu không đọc được QR
    fill: np.ndarray  # (số câu, 4): tỷ lệ diện tích có mực trong từng ô, 0 đến 1
    image: np.ndarray  # ảnh màu khung phiếu đã nắn phẳng, PX điểm ảnh trên 1 mm

    def jpeg(self) -> bytes:
        return cv2.imencode(".jpg", self.image, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()


def load_pages(path: Path) -> Iterator[np.ndarray]:
    """Các trang ảnh màu (BGR): ảnh có một trang, PDF từ máy quét có thể nhiều trang."""
    suffix = path.suffix.lower()
    if suffix in (".heic", ".heif"):
        raise ValueError("Ảnh HEIC của iPhone chưa đọc được. Hãy chuyển sang JPG.")
    if suffix != ".pdf":
        yield load_image(path)
        return
    try:
        pdf = pypdfium2.PdfDocument(path.read_bytes())
    except pypdfium2.PdfiumError as error:
        raise ValueError("Tệp PDF bị hỏng hoặc có mật khẩu.") from error
    with pdf:
        for page in pdf:
            scale = min(200 / 72, MAX_SIDE / max(page.get_size()))
            yield page.render(scale=scale, rev_byteorder=False).to_numpy()[..., :3].copy()


def load_image(path: Path) -> np.ndarray:
    """Đọc ảnh màu. Dùng imdecode vì imread có thể lỗi với đường dẫn tiếng Việt."""
    data = np.fromfile(path, np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None
    if image is None:
        raise ValueError("Tệp không phải ảnh hoặc bị hỏng.")
    return image


def read_sheet(image: np.ndarray) -> SheetScan:
    """Đọc một ảnh màu hoặc ảnh xám. Báo ValueError nếu không thấy đủ 4 mã góc."""
    if image.ndim == 2:
        image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    scale = MAX_SIDE / max(image.shape)
    if scale < 1:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    layout, corners = _find_frame(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))
    pad = PAD
    size = (round((sl.FRAME_WIDTH + 2 * pad) * PX), round((layout.height + 2 * pad) * PX))
    source, target = [], []
    for marker, (x, y) in layout.markers.items():
        m = sl.MARKER_SIZE
        source.extend(corners[marker])
        target.extend((x + dx + pad, y + dy + pad) for dx, dy in ((0, 0), (m, 0), (m, m), (0, m)))
    matrix, _ = cv2.findHomography(np.float32(source), np.float32(target) * PX)
    flat = cv2.warpPerspective(image, matrix, size, borderValue=(255, 255, 255))
    gray = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY)
    clean = _remove_shadow(gray)
    # Mực xanh sẫm nhất ở kênh đỏ, nên bút bi xanh nhạt vẫn thấy rõ như bút đen.
    ink = np.minimum(clean, _remove_shadow(flat[..., 2]))
    ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, _STROKE_GAP)

    # Chỉ đo phần trong của ô, bỏ viền in sẵn.
    radius = round((sl.BUBBLE_RADIUS - 0.6) * PX)
    span = np.arange(-radius, radius + 1)
    disk = span[:, None] ** 2 + span[None, :] ** 2 <= radius**2
    fill = np.zeros((layout.capacity, 4))
    for question in range(layout.capacity):
        for option in range(4):
            x, y = (round((v + pad) * PX) for v in layout.bubble(question, option))
            patch = ink[y - radius : y + radius + 1, x - radius : x + radius + 1]
            fill[question, option] = np.mean(patch[disk] < DARK)
    return SheetScan(layout, _read_code(gray, clean), fill, flat)


def _remove_shadow(channel: np.ndarray) -> np.ndarray:
    """Chia cho độ sáng của nền giấy để chỗ tối và chỗ sáng như nhau."""
    background = cv2.medianBlur(cv2.dilate(channel, np.ones((25, 25), np.uint8)), 51)
    return cv2.divide(channel, background, scale=255)


def _find_frame(image: np.ndarray) -> tuple[sl.SheetLayout, dict[int, np.ndarray]]:
    parameters = cv2.aruco.DetectorParameters()
    parameters.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    found, ids, _ = cv2.aruco.ArucoDetector(dictionary, parameters).detectMarkers(image)
    corners = (
        {} if ids is None else dict(zip(ids.flatten().tolist(), (c[0] for c in found), strict=True))
    )
    for layout in sl.LAYOUTS:
        if all(marker in corners for marker in layout.markers):
            return layout, corners
    raise ValueError("Không thấy đủ 4 góc khung phiếu. Hãy chụp lại, lấy đủ cả khung.")


def _read_code(*images: np.ndarray) -> str:
    """Đọc QR, thử lần lượt từng ảnh ở vài cỡ vì ảnh mờ có khi chỉ đọc được ở một cỡ."""
    left, top = (round((v + PAD - 2) * PX) for v in (sl.QR_LEFT, sl.QR_TOP))
    side = round((sl.QR_SIZE + 4) * PX)
    for scale in (1, 2, 1.5):
        for image in images:
            crop = image[top : top + side, left : left + side]
            crop = cv2.copyMakeBorder(crop, 24, 24, 24, 24, cv2.BORDER_CONSTANT, value=255)
            crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
            text, *_ = cv2.QRCodeDetector().detectAndDecode(crop)
            if text.startswith(sl.QR_PREFIX):
                return text.removeprefix(sl.QR_PREFIX)
    return ""
