"""Màu và thanh tỷ lệ của ba mức độ câu hỏi."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter

from app.ui import theme

# mức độ: (màu chữ, màu nền nhãn, màu trên thanh tổng quan)
LEVEL_COLORS = {
    1: (theme.MOSS, theme.MOSS_SOFT, theme.MOSS),
    2: (theme.ACCENT_DARK, theme.ACCENT_SOFT, theme.ACCENT),
    3: (theme.SURFACE, theme.ACCENT_DARK, theme.ACCENT_DARK),
}


def paint_level_bar(painter: QPainter, area: QRectF, counts: dict[int, int]) -> None:
    """Thanh tỷ lệ các mức độ, các đoạn cách nhau 2 px."""
    total = sum(counts.values())
    painter.setPen(Qt.PenStyle.NoPen)
    radius = area.height() / 2
    if not total:
        painter.setBrush(QColor(theme.BORDER))
        painter.drawRoundedRect(area, radius, radius)
        return
    shown = [level for level, count in counts.items() if count]
    usable = area.width() - 2 * (len(shown) - 1)
    left = area.left()
    for level in shown:
        width = usable * counts[level] / total
        painter.setBrush(QColor(LEVEL_COLORS[level][2]))
        painter.drawRoundedRect(QRectF(left, area.top(), width, area.height()), radius, radius)
        left += width + 2
