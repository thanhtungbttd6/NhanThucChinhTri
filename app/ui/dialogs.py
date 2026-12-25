"""Hộp thoại phủ mờ cửa sổ và thông báo nổi."""

import re

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QEvent,
    QPoint,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
)
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.ui import icons, sound, theme
from app.ui.widgets import SHADOW_MARGIN, Panel, button, label, paint_card

# kiểu: (icon, màu icon, màu nền, âm thanh). "leave" là hỏi trước khi bỏ việc đang làm dở.
KINDS = {
    "success": ("check", theme.SURFACE, theme.MOSS, "success"),
    "info": ("info", theme.TEXT, theme.ACCENT, "info"),
    "question": ("circle-help", theme.TEXT, theme.ACCENT, "open"),
    "warning": ("triangle-alert", theme.WARNING, theme.WARNING_SOFT, "warning"),
    "leave": (
        "triangle-alert",
        theme.WARNING,
        theme.WARNING_SOFT,
        "warning",
    ),  # bỏ việc đang làm dở
    "error": ("x", theme.SURFACE, theme.DANGER, "error"),
    "delete": ("trash-2", theme.DANGER, theme.DANGER_SOFT, "warning"),
}


class Badge(QWidget):
    """Huy hiệu tròn nảy nhẹ khi hộp thoại mở."""

    def __init__(self, kind: str, size: int = 76):
        super().__init__()
        self.setFixedSize(size, size)
        self._icon, self._color, self._background, _ = KINDS[kind]
        self._scale = 1.0
        self._animation = QPropertyAnimation(self, b"scale", self)
        self._animation.setDuration(380)
        self._animation.setStartValue(0.4)
        self._animation.setEndValue(1.0)
        self._animation.setEasingCurve(QEasingCurve.Type.OutBack)

    def _get_scale(self) -> float:
        return self._scale

    def _set_scale(self, value: float) -> None:
        self._scale = value
        self.update()

    scale = Property(float, _get_scale, _set_scale)

    def showEvent(self, event) -> None:
        self._animation.start()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = self.width()
        painter.translate(size / 2, size / 2)
        painter.scale(self._scale, self._scale)
        painter.setPen(Qt.PenStyle.NoPen)
        halo = QColor(self._background)
        halo.setAlphaF(0.25)
        painter.setBrush(halo)
        painter.drawEllipse(QRectF(-size * 0.45, -size * 0.45, size * 0.9, size * 0.9))
        painter.setBrush(QColor(self._background))
        painter.drawEllipse(QRectF(-size * 0.35, -size * 0.35, size * 0.7, size * 0.7))
        half = size * 0.17
        icons.paint_icon(painter, self._icon, QRectF(-half, -half, half * 2, half * 2), self._color)


class OverlayDialog(QDialog):
    """Hộp thoại nằm giữa cửa sổ chính, phần còn lại được làm mờ."""

    def __init__(self, parent: QWidget, width: int, padding: int = 26):
        super().__init__(parent.window())
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setModal(True)
        self.open_sound = "open"
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        self.panel = Panel(padding=padding, radius=22)
        available = parent.window().width() - 24
        self.panel.setFixedWidth(min(width + 2 * SHADOW_MARGIN, available))
        outer.addWidget(self.panel, alignment=Qt.AlignmentFlag.AlignCenter)
        self.body = self.panel.body
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(140)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)

    def showEvent(self, event) -> None:
        window = self.parentWidget()
        self.setGeometry(window.rect().translated(window.mapToGlobal(QPoint(0, 0))))
        self._fade.start()
        sound.play(self.open_sound)
        super().showEvent(event)

    def paintEvent(self, event) -> None:
        QPainter(self).fillRect(self.rect(), QColor(31, 30, 27, 110))


class MessageDialog(OverlayDialog):
    def __init__(self, parent, kind: str, title: str, text: str, accept: str, cancel: str = ""):
        super().__init__(parent, 430)
        self.setWindowTitle(title)
        self.open_sound = KINDS[kind][3]
        center = Qt.AlignmentFlag.AlignCenter
        self.body.addWidget(Badge(kind), alignment=center)
        heading = label(title, "title", wrap=True)
        heading.setAlignment(center)
        self.body.addWidget(heading)
        # Cho phép xuống dòng trong đường dẫn dài, nếu không hai đầu sẽ bị cắt.
        message = label(re.sub(r"([\\/])", "\\1\u200b", text), "muted", wrap=True)
        message.setAlignment(center)
        self.body.addWidget(message)
        self.body.addSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(10)
        style = {"delete": "danger", "leave": ""}.get(kind, "primary")
        ok = button(accept, kind=style, on_click=self.accept)
        if cancel:
            dismiss = button(
                cancel, kind="primary" if kind == "leave" else "", on_click=self.reject
            )
            row.addWidget(dismiss, 1)
        row.addWidget(ok, 1)
        self.body.addLayout(row)
        # Xóa hoặc bỏ việc đang làm: phím Enter rơi vào nút an toàn.
        default = dismiss if cancel and kind in ("delete", "leave") else ok
        default.setDefault(True)
        default.setFocus()


def inform(parent, kind: str, title: str, text: str) -> None:
    MessageDialog(parent, kind, title, text, "Đã hiểu").exec()


def confirm(parent, kind: str, title: str, text: str, accept: str, cancel="Hủy") -> bool:
    dialog = MessageDialog(parent, kind, title, text, accept, cancel)
    return dialog.exec() == QDialog.DialogCode.Accepted


class Toast(QWidget):
    """Thông báo nổi ở giữa cạnh dưới, tự ẩn sau vài giây."""

    DURATION = 3600

    def __init__(self, window: QWidget, kind: str, text: str):
        super().__init__(window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        name, color, background, sound_name = KINDS[kind]
        layout = QHBoxLayout(self)
        layout.setContentsMargins(34, 32, 38, 32)
        layout.setSpacing(12)
        mark = QLabel()
        mark.setPixmap(icons.pixmap(name, color, 16))
        mark.setFixedSize(QSize(30, 30))
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark.setStyleSheet(f"background: {background}; border-radius: 15px;")
        layout.addWidget(mark)
        message = label(text, "label", wrap=len(text) > 46)
        message.setMaximumWidth(340)
        if len(text) > 46:
            message.setMinimumWidth(320)
        layout.addWidget(message)
        self.adjustSize()
        self._slide = QPropertyAnimation(self, b"pos", self)
        self._slide.setDuration(260)
        self._slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        window.installEventFilter(self)
        self.show()
        self.raise_()
        self._move(self._hidden(), self._shown())
        sound.play(sound_name)
        QTimer.singleShot(self.DURATION, self, self.dismiss)

    def _shown(self) -> QPoint:
        parent = self.parentWidget()
        return QPoint((parent.width() - self.width()) // 2, parent.height() - self.height() - 8)

    def _hidden(self) -> QPoint:
        return QPoint(self._shown().x(), self.parentWidget().height())

    def _move(self, start: QPoint, end: QPoint) -> None:
        self._slide.stop()
        self._slide.setStartValue(start)
        self._slide.setEndValue(end)
        self._slide.start()

    def dismiss(self) -> None:
        self._slide.finished.connect(self.close)
        self._move(self.pos(), self._hidden())

    def mousePressEvent(self, event) -> None:
        self.dismiss()

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.Resize:
            self._slide.stop()
            self.move(self._shown())
        return False

    def paintEvent(self, event) -> None:
        m = SHADOW_MARGIN
        rect = QRectF(self.rect()).adjusted(m, m, -m, -m)
        paint_card(QPainter(self), rect, 16, 0.6)


def toast(parent: QWidget, text: str, kind: str = "success") -> None:
    window = parent.window()
    for old in window.findChildren(Toast):
        old.close()
    Toast(window, kind, text)
