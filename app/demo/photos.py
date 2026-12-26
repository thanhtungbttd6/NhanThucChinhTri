"""Ảnh phiếu tô giả: như ảnh chụp bằng điện thoại, có nghiêng, bóng đổ, mờ và nhiễu."""

from pathlib import Path

import cv2
import numpy as np
from PySide6.QtGui import QImage

from app.core.exams import Exam, Paper
from app.core.questions import LETTERS
from app.sheet import layout as sl
from app.sheet import render

DPI = 220
PENCIL = (60, 60, 60)
BLUE_PEN = (172, 78, 40)  # màu theo thứ tự lam, lục, đỏ của OpenCV


def printed(exam: Exam, paper: Paper) -> np.ndarray:
    """Ảnh màu của phiếu như vừa in ra."""
    image = render.page_image(lambda canvas: render.draw_sheet(canvas, exam, paper), DPI)
    image = image.convertToFormat(QImage.Format.Format_BGR888)
    data = np.frombuffer(image.constBits(), np.uint8)
    rows = data.reshape(image.height(), image.bytesPerLine())[:, : 3 * image.width()]
    return rows.reshape(image.height(), image.width(), 3).copy()


def shade(page, layout, question: int, option: int, rng, radius=2.5, ink=60) -> None:
    """Tô một ô, lệch tâm một chút như tô tay. Bút bi để lại nhiều nét gạch sát nhau."""
    x, y = layout.bubble(question, option)
    scale = DPI / 25.4
    center = (
        round((sl.FRAME_LEFT + x + rng.uniform(-0.3, 0.3)) * scale),
        round((sl.FRAME_TOP + y + rng.uniform(-0.3, 0.3)) * scale),
    )
    if isinstance(ink, int):
        ink = (ink,) * 3
    if len(set(ink)) == 1:
        cv2.circle(page, center, round(radius * scale), ink, -1, cv2.LINE_AA)
        return
    heights = np.arange(-radius, radius, 0.42)
    points = [
        (
            center[0] + (-1) ** n * np.sqrt(radius**2 - h**2) * scale * rng.uniform(0.85, 1.05),
            center[1] + (h + rng.uniform(-0.08, 0.08)) * scale,
        )
        for n, h in enumerate(heights)
    ]
    line = np.round(points).astype(np.int32)
    cv2.polylines(page, [line], False, ink, max(1, round(0.5 * scale)), cv2.LINE_AA)


def photograph(page: np.ndarray, rng, angle: float = 0.0) -> np.ndarray:
    """Nghiêng, phối cảnh, bóng đổ, mờ, nhiễu và nén JPEG."""
    height, width = page.shape[:2]
    source = np.float32([(0, 0), (width, 0), (width, height), (0, height)])
    target = source + rng.uniform(-0.05, 0.05, (4, 2)).astype(np.float32) * width
    matrix = cv2.getPerspectiveTransform(source, target + width * 0.15)
    size = (round(width * 1.3), round(height * 1.3))
    photo = cv2.warpPerspective(page, matrix, size, borderValue=(90, 100, 110))
    turn = cv2.getRotationMatrix2D((size[0] / 2, size[1] / 2), angle, 0.85)
    photo = cv2.warpAffine(photo, turn, size, borderValue=(90, 100, 110))
    light = np.linspace(0.55, 1.0, size[0])[None, :] * np.linspace(1.0, 0.85, size[1])[:, None]
    photo = cv2.GaussianBlur(photo * light[..., None], (0, 0), 1.2)
    photo += rng.normal(0, 5, photo.shape)
    _, data = cv2.imencode(".jpg", np.clip(photo, 0, 255).astype(np.uint8), [1, 75])
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def answered_page(exam: Exam, paper: Paper, answers: str, rng, ink=PENCIL) -> np.ndarray:
    """Phiếu đã tô. Trong `answers`, "-" là bỏ trống, "*" là tô hai ô, "~" là tô mờ."""
    page, layout = printed(exam, paper), sl.layout_for(exam.question_count)
    for question, answer in enumerate(answers):
        if answer in LETTERS:
            shade(page, layout, question, LETTERS.index(answer), rng, ink=ink)
        elif answer == "*":
            shade(page, layout, question, 0, rng, ink=ink)
            shade(page, layout, question, 2, rng, ink=ink)
        elif answer == "~":
            shade(page, layout, question, 1, rng, radius=1.4, ink=ink)
    return page


def answered_photo(
    exam: Exam, paper: Paper, answers: str, rng, angle=0.0, ink=PENCIL
) -> np.ndarray:
    return photograph(answered_page(exam, paper, answers, rng, ink), rng, angle)


def save(path: Path, image: np.ndarray) -> None:
    """Ghi JPG hoặc PNG theo đuôi tệp."""
    path.write_bytes(cv2.imencode(path.suffix, image)[1].tobytes())
