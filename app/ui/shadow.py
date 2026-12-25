"""Bóng đổ mềm, dựng sẵn thành ảnh chín mảnh để vẽ nhanh ở mọi kích thước thẻ."""

from functools import lru_cache

import cv2
import numpy as np
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap

from app.ui import theme

RATIO = 2
REACH = 22
STEPS = 8


@lru_cache(maxsize=64)
def _tile(radius: int, step: int) -> QPixmap:
    lift = step / STEPS
    corner = REACH + radius + 4
    size = (corner * 2 + 2) * RATIO
    mask = QImage(size, size, QImage.Format.Format_Grayscale8)
    mask.fill(0)
    painter = QPainter(mask)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("white"))
    painter.setPen(QColor("white"))
    edge = REACH * RATIO
    inner = size - 2 * edge
    painter.drawRoundedRect(edge, edge, inner, inner, radius * RATIO, radius * RATIO)
    painter.end()
    pixels = np.frombuffer(mask.constBits(), np.uint8).reshape(size, mask.bytesPerLine())
    alpha = pixels[:, :size].astype(np.float32) / 255
    alpha = cv2.GaussianBlur(alpha, (0, 0), (6 + 2 * lift) * RATIO) * (0.13 + 0.07 * lift)
    color = QColor(theme.SHADOW)
    channels = [color.blue(), color.green(), color.red(), 255]
    data = np.stack([np.rint(alpha * c) for c in channels], axis=-1).astype(np.uint8)
    image = QImage(
        data.tobytes(), size, size, size * 4, QImage.Format.Format_ARGB32_Premultiplied
    ).copy()
    return QPixmap.fromImage(image)


def paint(painter: QPainter, rect: QRectF, radius: int, lift: float) -> None:
    tile = _tile(radius, round(max(0.0, min(1.0, lift)) * STEPS))
    corner = REACH + radius + 4
    offset = 4 + 4 * lift
    target = rect.adjusted(-REACH, -REACH, REACH, REACH).translated(0, offset)
    source = QRectF(tile.rect())

    def cuts(start: float, end: float, edge: float) -> list[tuple[float, float]]:
        points = (start, start + edge, end - edge, end)
        return [(a, b - a) for a, b in zip(points, points[1:], strict=False)]

    columns = zip(
        cuts(target.left(), target.right(), corner),
        cuts(0, source.width(), corner * RATIO),
        strict=True,
    )
    for (x, width), (source_x, source_width) in columns:
        rows = zip(
            cuts(target.top(), target.bottom(), corner),
            cuts(0, source.height(), corner * RATIO),
            strict=True,
        )
        for (y, height), (source_y, source_height) in rows:
            painter.drawPixmap(
                QRectF(x, y, width, height),
                tile,
                QRectF(source_x, source_y, source_width, source_height),
            )
