"""Thành phần dùng chung: nút, mặt thẻ đổ bóng, thẻ chức năng, nhãn."""

from fractions import Fraction

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QLocale,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.ui import icons, shadow, sound, theme

SHADOW_MARGIN = 20


def label(text: str = "", role: str = "", wrap: bool = False) -> QLabel:
    result = QLabel(text)
    result.setTextFormat(Qt.TextFormat.PlainText)
    if role:
        result.setProperty("role", role)
    result.setWordWrap(wrap)
    return result


def button(
    text: str = "", icon: str = "", kind: str = "", on_click=None, tooltip: str = ""
) -> QPushButton:
    result = QPushButton(text)
    result.setCursor(Qt.CursorShape.PointingHandCursor)
    result.setProperty("kind", kind)
    if icon:
        color = theme.SURFACE if kind == "danger" else theme.TEXT
        size = 22 if kind == "hero" else 18
        gap = 6 if text or kind == "danger" else 0
        result.setIcon(icons.spaced_icon(icon, color, size, gap, before=kind == "hero"))
        result.setIconSize(QSize(size + gap, size))
    if tooltip:
        result.setToolTip(tooltip)
        result.setAccessibleName(tooltip)
    # Tiếng bấm phát trước để tiếng của hộp thoại (nếu mở) thay thế nó.
    result.clicked.connect(lambda: sound.play("click"))
    if on_click:
        result.clicked.connect(lambda: on_click())
    return result


def paint_card(
    painter: QPainter, rect: QRectF, radius: int, lift: float = 0.0, border: str = theme.BORDER
) -> None:
    """Vẽ mặt thẻ bo tròn có bóng mềm. `lift` từ 0 đến 1 làm bóng sâu hơn."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    shadow.paint(painter, rect, radius, lift)
    painter.setBrush(QColor(theme.SURFACE))
    painter.setPen(QPen(QColor(border), 1))
    painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)


class Panel(QWidget):
    """Khung nội dung nền trắng, bo góc, đổ bóng nhẹ."""

    def __init__(self, padding: int = 20, radius: int = 18, parent: QWidget | None = None):
        super().__init__(parent)
        self._radius = radius
        self.body = QVBoxLayout(self)
        margin = SHADOW_MARGIN + padding
        self.body.setContentsMargins(margin, margin, margin, margin)
        self.body.setSpacing(12)

    def paintEvent(self, event) -> None:
        m = SHADOW_MARGIN
        rect = QRectF(self.rect()).adjusted(m, m, -m, -m)
        paint_card(QPainter(self), rect, self._radius)


class FeatureCard(QAbstractButton):
    """Thẻ chức năng ở trang chủ, nổi lên khi rê chuột hoặc chọn bằng bàn phím."""

    WIDTH = 280
    HEIGHT = 220

    def __init__(self, title: str, description: str, art: str, badge: str = "", ready=True):
        super().__init__()
        self.setAccessibleName(title)
        self.setAccessibleDescription(description)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self._lift = 0.0
        self._animation = QPropertyAnimation(self, b"lift", self)
        self._animation.setDuration(160)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.clicked.connect(lambda: sound.play("click"))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(38, 32, 38, 28)
        layout.setSpacing(2)
        top = QHBoxLayout()
        top.addWidget(icons.Illustration(art, QSize(110, 88)))
        top.addStretch()
        self.badge = label(badge, "chip" if ready else "muted")
        self.badge.setVisible(bool(badge))
        top.addWidget(self.badge, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top)
        layout.addSpacing(8)
        layout.addWidget(label(title, "heading"))
        text = label(description, "muted", wrap=True)
        text.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(text, 1)
        for child in self.findChildren(QWidget):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def set_badge(self, text: str) -> None:
        self.badge.setText(text)
        self.badge.setVisible(bool(text))

    def _get_lift(self) -> float:
        return self._lift

    def _set_lift(self, value: float) -> None:
        self._lift = value
        self.update()

    lift = Property(float, _get_lift, _set_lift)

    def _animate(self, target: float) -> None:
        self._animation.stop()
        self._animation.setStartValue(self._lift)
        self._animation.setEndValue(target)
        self._animation.start()

    def enterEvent(self, event) -> None:
        self._animate(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._animate(1.0 if self.hasFocus() else 0.0)
        super().leaveEvent(event)

    def focusInEvent(self, event) -> None:
        self._animate(1.0)
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self._animate(1.0 if self.underMouse() else 0.0)
        super().focusOutEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        m = SHADOW_MARGIN
        rect = QRectF(self.rect()).adjusted(m, m, -m, -m).translated(0, -2 * self._lift)
        if self.isDown():
            rect = rect.adjusted(2, 2, -2, -2)
        active = self._lift > 0.5
        paint_card(painter, rect, 20, self._lift, theme.ACCENT if active else theme.BORDER)
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(theme.MOSS), 2))
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 19, 19)


class SoundButton(QPushButton):
    """Nút bật hoặc tắt âm thanh."""

    toggled_sound = Signal(bool)

    def __init__(self):
        super().__init__()
        self.setProperty("kind", "icon")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(20, 20))
        self.clicked.connect(self._toggle)
        self.refresh()

    def _toggle(self) -> None:
        sound.set_enabled(not sound.is_enabled())
        sound.play("info")
        self.refresh()
        self.toggled_sound.emit(sound.is_enabled())

    def refresh(self) -> None:
        on = sound.is_enabled()
        self.setIcon(icons.icon("volume-2" if on else "volume-x"))
        text = "Âm thanh đang bật" if on else "Âm thanh đang tắt"
        self.setToolTip(text)
        self.setAccessibleName(text)


class Tile(QAbstractButton):
    """Ô bấm để lọc. Ô đang chọn có viền cam đậm và nền cam nhạt."""

    def __init__(self, name: str):
        super().__init__()
        self.setCheckable(True)
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.clicked.connect(lambda: sound.play("click"))

    def paint_frame(self, painter: QPainter) -> QRectF:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        active = self.isChecked()
        painter.setBrush(QColor(theme.ACCENT_SOFT if active else theme.SURFACE))
        edge = theme.ACCENT if active or self.underMouse() else theme.BORDER
        if self.hasFocus():
            edge = theme.MOSS
        painter.setPen(QPen(QColor(edge), 2 if active or self.hasFocus() else 1))
        painter.drawRoundedRect(rect, 14, 14)
        return rect

    def enterEvent(self, event) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.update()
        super().leaveEvent(event)

    @staticmethod
    def bold_font(size: int = 14) -> QFont:
        font = QFont(theme.FONT_FAMILY)
        font.setPixelSize(size)
        font.setWeight(QFont.Weight.DemiBold)
        return font


class Stepper(QWidget):
    """Ô nhập số có nút trừ và cộng hai bên."""

    changed = Signal(int)

    def __init__(self, name: str, low: int, high: int, value: int, step: int = 1, suffix=""):
        super().__init__()
        self.box = QSpinBox()
        self.box.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.box.setAccessibleName(name)
        self.box.setRange(low, high)
        self.box.setSingleStep(step)
        self.box.setSuffix(suffix)
        self.box.setValue(value)
        self.box.setFixedWidth(84)
        self.box.valueChanged.connect(self.changed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(button("", "minus", "icon", self.box.stepDown, f"Giảm {name.lower()}"))
        layout.addWidget(self.box)
        layout.addWidget(button("", "plus", "icon", self.box.stepUp, f"Tăng {name.lower()}"))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def value(self) -> int:
        return self.box.value()

    def set_value(self, value: int) -> None:
        self.box.setValue(value)


class ScoreStepper(QWidget):
    """Ô nhập điểm từ 0 đến 10, mỗi lần bấm tăng hoặc giảm 0,5."""

    changed = Signal()

    def __init__(self, name: str, value: Fraction):
        super().__init__()
        self.box = QDoubleSpinBox()
        self.box.setLocale(QLocale(QLocale.Language.Vietnamese))
        self.box.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.box.setAccessibleName(name)
        self.box.setDecimals(1)
        self.box.setRange(0, 10)
        self.box.setSingleStep(0.5)
        self.box.setFixedWidth(84)
        self.set_value(value)
        self.box.valueChanged.connect(lambda: self.changed.emit())
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(button("", "minus", "icon", self.box.stepDown, f"Giảm {name.lower()}"))
        layout.addWidget(self.box)
        layout.addWidget(button("", "plus", "icon", self.box.stepUp, f"Tăng {name.lower()}"))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def value(self) -> Fraction:
        return Fraction(round(self.box.value() * 10), 10)

    def set_value(self, value: Fraction) -> None:
        self.box.setValue(float(value))


class PageHeader(QWidget):
    """Đầu trang con: nút về trang chủ, tên trang và các thao tác chính."""

    back = Signal()

    def __init__(self, title: str, subtitle: str, *actions: QWidget, back_text="Trang chủ"):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 0)
        layout.setSpacing(10)
        self._back_text = back_text
        self.back_button = button(back_text, "arrow-left", on_click=self.back.emit)
        layout.addWidget(self.back_button)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        texts.addWidget(label(title, "title"))
        texts.addWidget(label(subtitle, "muted"))
        layout.addSpacing(6)
        layout.addLayout(texts)
        layout.addStretch()
        for action in actions:
            layout.addWidget(action)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def set_back_text(self, text: str = "") -> None:
        """Đổi chữ trên nút quay lại, để trống là về chữ ban đầu."""
        self.back_button.setText(text or self._back_text)
