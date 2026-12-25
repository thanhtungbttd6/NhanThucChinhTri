"""Vẽ icon và hình minh họa SVG, sắc nét ở mọi tỷ lệ màn hình."""

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QSizePolicy, QWidget

from app.paths import ASSETS
from app.ui import theme


@lru_cache(maxsize=256)
def _renderer(name: str, color: str) -> QSvgRenderer:
    svg = (ASSETS / "icons" / f"{name}.svg").read_text(encoding="utf-8")
    return QSvgRenderer(QByteArray(svg.replace("currentColor", color).encode()))


def paint_icon(painter: QPainter, name: str, rect: QRectF, color: str = theme.TEXT) -> None:
    _renderer(name, color).render(painter, rect)


@lru_cache(maxsize=256)
def pixmap(name: str, color: str = theme.TEXT, size: int = 20, ratio: int = 3) -> QPixmap:
    result = QPixmap(QSize(size, size) * ratio)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    paint_icon(painter, name, QRectF(0, 0, size * ratio, size * ratio), color)
    painter.end()
    result.setDevicePixelRatio(ratio)
    return result


def icon(name: str, color: str = theme.TEXT) -> QIcon:
    result = QIcon(pixmap(name, color))
    result.addPixmap(pixmap(name, "#A5A299"), QIcon.Mode.Disabled)
    return result


def spaced_icon(name: str, color: str, size: int, gap: int, before: bool = False) -> QIcon:
    """Icon có thêm khoảng trống để không dính vào chữ trên nút."""

    def padded(tint: str) -> QPixmap:
        source = pixmap(name, tint, size)
        ratio = source.devicePixelRatio()
        result = QPixmap(int((size + gap) * ratio), int(size * ratio))
        result.setDevicePixelRatio(ratio)
        result.fill(Qt.GlobalColor.transparent)
        painter = QPainter(result)
        painter.drawPixmap(gap if before else 0, 0, source)
        painter.end()
        return result

    result = QIcon(padded(color))
    result.addPixmap(padded("#A5A299"), QIcon.Mode.Disabled)
    return result


class Illustration(QWidget):
    """Hình minh họa SVG giữ đúng tỷ lệ khi đổi kích thước."""

    def __init__(self, name: str, size: QSize, parent: QWidget | None = None):
        super().__init__(parent)
        self._svg = QSvgRenderer(str(ASSETS / "illustrations" / f"{name}.svg"), self)
        self._size = size
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def sizeHint(self) -> QSize:
        return self._size

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        view = self._svg.defaultSize().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        self._svg.render(
            painter,
            QRectF(
                (self.width() - view.width()) / 2,
                (self.height() - view.height()) / 2,
                view.width(),
                view.height(),
            ),
        )
