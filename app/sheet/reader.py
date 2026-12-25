"""Đọc phiếu trả lời từ ảnh chụp: tìm khung, nắn phẳng, đo độ đen, đọc mã phiếu."""

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from app.sheet import layout as sl

PX = 8  # số điểm ảnh trên 1 mm sau khi nắn phẳng
MAX_SIDE = 3000
DARK = 150  # sau khi khử bóng, nhỏ hơn mức này là có mực


@dataclass(frozen=True)
class SheetScan:
    layout: sl.SheetLayout
    code: str  # rỗng nếu không đọc được QR
    fill: np.ndarray  # (số câu, 4): tỷ lệ diện tích có mực trong từng ô, 0 đến 1


def load_image(path: Path) -> np.ndarray:
    """Đọc ảnh xám. Dùng imdecode vì imread có thể lỗi với đường dẫn tiếng Việt."""
    image = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_GRAYSCALE)
    if image is None:
        raise ValueError("Tệp không phải ảnh hoặc bị hỏng.")
    return image


def read_sheet(image: np.ndarray) -> SheetScan:
    """Đọc một ảnh xám. Báo ValueError nếu không thấy đủ 4 mã góc."""
    scale = MAX_SIDE / max(image.shape)
    if scale < 1:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    layout, corners = _find_frame(image)
    pad = 2  # mm, giữ viền trắng quanh mã
    size = (round((sl.FRAME_WIDTH + 2 * pad) * PX), round((layout.height + 2 * pad) * PX))
    source, target = [], []
    for marker, (x, y) in layout.markers.items():
        m = sl.MARKER_SIZE
        source.extend(corners[marker])
        target.extend((x + dx + pad, y + dy + pad) for dx, dy in ((0, 0), (m, 0), (m, m), (0, m)))
    matrix, _ = cv2.findHomography(np.float32(source), np.float32(target) * PX)
    flat = cv2.warpPerspective(image, matrix, size, borderValue=255)
    background = cv2.medianBlur(cv2.dilate(flat, np.ones((25, 25), np.uint8)), 51)
    clean = cv2.divide(flat, background, scale=255)

    # Chỉ đo phần trong của ô, bỏ viền in sẵn.
    radius = round((sl.BUBBLE_RADIUS - 0.6) * PX)
    span = np.arange(-radius, radius + 1)
    disk = span[:, None] ** 2 + span[None, :] ** 2 <= radius**2
    fill = np.zeros((layout.capacity, 4))
    for question in range(layout.capacity):
        for option in range(4):
            x, y = (round((v + pad) * PX) for v in layout.bubble(question, option))
            patch = clean[y - radius : y + radius + 1, x - radius : x + radius + 1]
            fill[question, option] = np.mean(patch[disk] < DARK)
    return SheetScan(layout, _read_code(flat, pad), fill)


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
    raise ValueError("Không thấy đủ 4 góc khung phiếu.")


def _read_code(flat: np.ndarray, pad: int) -> str:
    left, top = (round((v + pad - 2) * PX) for v in (sl.QR_LEFT, sl.QR_TOP))
    side = round((sl.QR_SIZE + 4) * PX)
    crop = flat[top : top + side, left : left + side]
    crop = cv2.copyMakeBorder(crop, 24, 24, 24, 24, cv2.BORDER_CONSTANT, value=255)
    text, *_ = cv2.QRCodeDetector().detectAndDecode(crop)
    return text.removeprefix(sl.QR_PREFIX) if text.startswith(sl.QR_PREFIX) else ""
