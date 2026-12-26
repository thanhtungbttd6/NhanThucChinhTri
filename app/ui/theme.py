"""Màu sắc, phông chữ và kiểu dáng chung của giao diện."""

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from app.paths import ASSETS

BACKGROUND = "#F5F4F0"
SURFACE = "#FFFFFF"
SURFACE_ALT = "#FAF9F6"
BORDER = "#E3E1D9"
BORDER_STRONG = "#CFCCC1"
TEXT = "#1F1E1B"
TEXT_MUTED = "#66635B"
ACCENT = "#E08A66"
ACCENT_HOVER = "#E89A79"
ACCENT_PRESSED = "#CF7852"
ACCENT_SOFT = "#FBEDE5"
ACCENT_DARK = "#9A4A28"  # chữ và icon cam trên nền sáng
MOSS = "#3F5B4B"
MOSS_SOFT = "#E8EEEA"
DANGER = "#B3402E"
DANGER_SOFT = "#FAEAE6"
WARNING = "#8A5A00"
WARNING_SOFT = "#FBF1DA"
# Màu trong biểu đồ. Bốn mức xếp loại đã thử phân biệt được với người mù màu.
CHART_GRADES = {
    "excellent": "#14754F",
    "good": "#6DB98D",
    "passed": "#E2A02F",
    "failed": "#B3402E",
}
CHART_SOFT = "#F0C9B7"
# Huy chương hạng nhất, nhì, ba: (màu icon, màu nền). Luôn kèm số hạng.
MEDALS = (("#8A5A00", "#FBE7B4"), ("#5B6470", "#E6E9ED"), ("#9A4A28", "#F6DCCB"))
SHADOW = "#3A3428"

FONT_FAMILY = "Be Vietnam Pro"

_STYLE = f"""
* {{ font-family: "{FONT_FAMILY}"; font-size: 14px; color: {TEXT}; }}
QWidget#window {{ background: {BACKGROUND}; }}
QLabel {{ background: transparent; }}
QLabel[role="display"] {{ font-size: 32px; font-weight: 700; }}
QLabel[role="figure"] {{ font-size: 48px; font-weight: 700; }}
QLabel[role="number"] {{ font-size: 24px; font-weight: 600; }}
QLabel[role="title"] {{ font-size: 22px; font-weight: 700; }}
QLabel[role="heading"] {{ font-size: 17px; font-weight: 600; }}
QLabel[role="label"] {{ font-weight: 600; }}
QLabel[role="muted"] {{ color: {TEXT_MUTED}; }}
QLabel[role="lead"] {{ font-size: 16px; color: {TEXT_MUTED}; }}
QLabel[role="group"] {{ color: {MOSS}; font-weight: 600; }}
QLabel[role="error"] {{ color: {DANGER}; }}
QLabel[role="chip"] {{
    background: {MOSS_SOFT}; color: {MOSS}; font-weight: 600;
    border-radius: 13px; padding: 4px 12px;
}}

QLabel[role="chip-error"] {{
    background: {DANGER_SOFT}; color: {DANGER}; font-weight: 600;
    border-radius: 13px; padding: 4px 12px;
}}
QLabel[role="short"] {{ font-size: 17px; font-weight: 600; color: {DANGER}; }}
QLabel[role="page"] {{ background: {SURFACE}; border: 1px solid {BORDER_STRONG}; }}
QFrame[role="divider"] {{ background: {BORDER}; }}
QLabel[role="passage"] {{
    background: {ACCENT_SOFT}; border-left: 3px solid {ACCENT}; padding: 6px 10px;
}}
QLabel[role="option-text"] {{ padding: 6px 13px; }}
QFrame[role="problem"] {{
    background: {WARNING_SOFT}; border: 1px solid {WARNING}; border-radius: 12px;
}}

QPushButton {{
    background: {SURFACE}; border: 1px solid {BORDER_STRONG}; border-radius: 12px;
    padding: 0 16px; min-height: 40px; font-weight: 600;
}}
QPushButton:hover {{ background: {SURFACE_ALT}; border-color: {ACCENT}; }}
QPushButton:pressed {{ background: {ACCENT_SOFT}; }}
QPushButton:focus {{ border: 2px solid {MOSS}; padding: 0 15px; }}
QPushButton:disabled {{ color: #A5A299; background: {BACKGROUND}; border-color: {BORDER}; }}
QPushButton[kind="primary"] {{ background: {ACCENT}; border-color: {ACCENT}; }}
QPushButton[kind="primary"]:hover {{ background: {ACCENT_HOVER}; }}
QPushButton[kind="primary"]:pressed {{ background: {ACCENT_PRESSED}; }}
QPushButton[kind="primary"]:focus {{ border-color: {MOSS}; }}
QPushButton[kind="primary"]:disabled {{
    background: #EFE3DC; border-color: #EFE3DC; color: #938A83;
}}
QPushButton[kind="danger"] {{ background: {DANGER}; border-color: {DANGER}; color: {SURFACE}; }}
QPushButton[kind="danger"]:hover {{ background: #9E3626; }}
QPushButton[kind="danger"]:focus {{ border-color: {TEXT}; }}
QPushButton[kind="corner"] {{
    background: transparent; border: none; border-radius: 6px; padding: 0; min-height: 0;
}}
QPushButton[kind="corner"]:hover {{ background: {ACCENT_SOFT}; }}
QPushButton[kind="icon"] {{ padding: 0; min-width: 40px; max-width: 40px; }}
QPushButton[kind="hero"] {{
    background: {ACCENT}; border-color: {ACCENT}; border-radius: 16px;
    min-height: 54px; padding: 0 28px; font-size: 17px;
}}
QPushButton[kind="hero"]:hover {{ background: {ACCENT_HOVER}; }}
QPushButton[kind="hero"]:pressed {{ background: {ACCENT_PRESSED}; }}
QPushButton[kind="hero"]:focus {{ border-color: {MOSS}; padding: 0 27px; }}

QPushButton[kind="choice"] {{
    padding: 0; min-width: 38px; max-width: 38px; min-height: 38px; max-height: 38px;
    border-radius: 20px; color: {TEXT_MUTED};
}}
QPushButton[kind="choice"]:checked {{
    background: {MOSS}; border-color: {MOSS}; color: {SURFACE};
}}
QPushButton[kind="step"], QPushButton[kind="chip"] {{
    border-radius: 18px; min-height: 34px; padding: 0 14px;
}}
QPushButton[kind="step"]:disabled {{ color: {TEXT_MUTED}; border-color: {BORDER}; }}
QPushButton[kind="step"]:checked, QPushButton[kind="step"]:checked:disabled {{
    background: {ACCENT_SOFT}; border: 2px solid {ACCENT}; color: {TEXT};
}}
QPushButton[kind="chip"]:checked {{
    background: {MOSS_SOFT}; border: 1px solid {MOSS}; color: {MOSS};
}}
QCheckBox {{ spacing: 10px; font-weight: 600; }}
QCheckBox::indicator {{
    width: 20px; height: 20px; border: 1px solid {BORDER_STRONG}; border-radius: 6px;
    background: {SURFACE};
}}
QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:focus {{ border: 2px solid {MOSS}; width: 18px; height: 18px; }}
QCheckBox::indicator:checked {{
    background: {MOSS}; border-color: {MOSS}; image: url("%CHECK%");
}}
QFrame[role="option"] {{
    background: {SURFACE_ALT}; border: 1px solid {BORDER}; border-radius: 12px;
}}
QFrame[role="answer"] {{
    background: {MOSS_SOFT}; border: 2px solid {MOSS}; border-radius: 12px;
}}
QLabel[role="letter"] {{
    background: {SURFACE}; border: 1px solid {BORDER_STRONG}; border-radius: 15px;
    color: {TEXT_MUTED}; font-weight: 600;
}}
QLabel[role="letter-on"] {{
    background: {MOSS}; border-radius: 15px; color: {SURFACE}; font-weight: 600;
}}

QLineEdit, QComboBox, QAbstractSpinBox {{
    background: {SURFACE}; border: 1px solid {BORDER_STRONG}; border-radius: 10px;
    padding: 0 12px; min-height: 38px; selection-background-color: {ACCENT};
    selection-color: {TEXT};
}}
QLineEdit:hover, QComboBox:hover, QAbstractSpinBox:hover {{ border-color: {ACCENT}; }}
QLineEdit:focus, QComboBox:focus, QAbstractSpinBox:focus {{
    border: 2px solid {ACCENT}; padding: 0 11px;
}}
QAbstractSpinBox QLineEdit, QAbstractSpinBox QLineEdit:focus {{
    border: none; padding: 0; min-height: 30px; background: transparent;
}}
QDateEdit::drop-down {{ border: none; width: 30px; }}
QDateEdit::down-arrow {{ image: url("%CHEVRON%"); width: 16px; height: 16px; }}
QCalendarWidget QWidget#qt_calendar_navigationbar {{ background: {SURFACE_ALT}; }}
QCalendarWidget QToolButton {{
    border: none; border-radius: 8px; padding: 6px 10px; font-weight: 600;
}}
QCalendarWidget QToolButton:hover {{ background: {ACCENT_SOFT}; }}
QCalendarWidget QAbstractItemView {{
    selection-background-color: {ACCENT}; selection-color: {TEXT};
}}
QLineEdit[invalid="true"], QComboBox[invalid="true"] {{ border: 2px solid {DANGER}; }}
QPlainTextEdit {{
    background: {SURFACE}; border: 1px solid {BORDER_STRONG}; border-radius: 10px;
    padding: 5px 8px; selection-background-color: {ACCENT}; selection-color: {TEXT};
}}
QPlainTextEdit:hover {{ border-color: {ACCENT}; }}
QPlainTextEdit:focus {{ border: 2px solid {ACCENT}; padding: 4px 7px; }}
QPlainTextEdit[invalid="true"] {{ border: 2px solid {DANGER}; }}
QComboBox::drop-down {{ border: none; width: 30px; }}
QComboBox::down-arrow {{ image: url("%CHEVRON%"); width: 16px; height: 16px; }}
QComboBox QLineEdit {{ border: none; padding: 0; min-height: 30px; background: transparent; }}
QComboBox QAbstractItemView {{
    background: {SURFACE}; border: 1px solid {BORDER_STRONG}; padding: 4px; outline: none;
    selection-background-color: {ACCENT_SOFT}; selection-color: {TEXT};
}}
QComboBox QAbstractItemView::item {{ min-height: 32px; padding: 0 8px; }}

QTableView, QListWidget {{
    background: {SURFACE}; border: none; outline: none;
    selection-background-color: {ACCENT_SOFT}; selection-color: {TEXT};
}}
QListWidget::item {{ min-height: 42px; padding: 0 10px; border-radius: 10px; }}
QListWidget::item:hover {{ background: {SURFACE_ALT}; }}
QListWidget::item:selected {{ background: {ACCENT_SOFT}; color: {TEXT}; }}
QTableView::item {{ padding: 0 9px; }}
QHeaderView {{ background: {SURFACE_ALT}; border: none; }}
QHeaderView::section {{
    background: {SURFACE_ALT}; color: {TEXT_MUTED}; font-weight: 600; border: none;
    border-bottom: 1px solid {BORDER}; padding: 0 12px; min-height: 42px;
}}
QHeaderView::section:hover {{ color: {TEXT}; }}
QHeaderView::up-arrow {{ image: url("%UP%"); width: 14px; height: 14px; }}
QHeaderView::down-arrow {{ image: url("%DOWN%"); width: 14px; height: 14px; }}

QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
QScrollBar::handle {{ background: {BORDER_STRONG}; border-radius: 4px; }}
QScrollBar::handle:hover {{ background: #B3AFA2; }}
QScrollBar::handle:vertical {{ min-height: 36px; }}
QScrollBar::handle:horizontal {{ min-width: 36px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QProgressBar {{
    background: {BORDER}; border: none; border-radius: 4px; max-height: 8px; min-height: 8px;
}}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
QToolTip {{
    background: {TEXT}; color: {SURFACE}; border: none; padding: 6px 8px;
}}
"""


def apply(app: QApplication) -> None:
    for path in sorted((ASSETS / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(path))
    font = QFont(FONT_FAMILY)
    font.setPixelSize(14)
    app.setFont(font)
    app.setStyle("Fusion")
    style = _STYLE
    # QSS không đổi được màu SVG, nên các mũi tên dùng tệp riêng đã tô màu.
    for token, name in (
        ("%CHEVRON%", "chevron"),
        ("%UP%", "sort-up"),
        ("%DOWN%", "sort-down"),
        ("%CHECK%", "check"),
    ):
        style = style.replace(token, (ASSETS / "icons" / "qss" / f"{name}.svg").as_posix())
    app.setStyleSheet(style)
