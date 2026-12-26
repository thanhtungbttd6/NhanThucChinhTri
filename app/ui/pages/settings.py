"""Cài đặt: mức điểm xếp loại, tên đơn vị, âm thanh, sao lưu và phục hồi."""

import logging
from collections.abc import Callable
from datetime import datetime
from fractions import Fraction
from pathlib import Path

from PySide6.QtCore import QRect, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.core.grading import EXCELLENT, FAILED, GOOD, GRADES, PASSED, Thresholds, format_score
from app.data.backup import restore_backup, save_backup
from app.data.database import Database
from app.demo import FILES
from app.ui import dialogs, icons, sound, theme
from app.ui.forms import documents
from app.ui.pages.scan_dialogs import GRADE_STYLES
from app.ui.table import paint_text
from app.ui.widgets import PageHeader, Panel, ScoreStepper, button, label

MAX_UNIT_LENGTH = 100
BACKUP_FILTER = "Bản sao lưu (*.zip *.db)"


class GradeScale(QWidget):
    """Thang điểm từ 0 đến 10 chia theo mức xếp loại."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(66)
        self.setAccessibleName("Thang điểm xếp loại")
        self._marks = Thresholds()

    def set_marks(self, marks: Thresholds) -> None:
        self._marks = marks
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(self.font())
        marks = self._marks
        edges = (0, marks.passed, marks.good, marks.excellent, 10)
        unit = (self.width() - 20) / 10
        for grade, low, high in zip(
            (FAILED, PASSED, GOOD, EXCELLENT), edges, edges[1:], strict=False
        ):
            block = QRectF(10 + float(low) * unit, 24, float(high - low) * unit - 2, 12)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.CHART_GRADES[grade]))
            if block.width() > 0:
                painter.drawRoundedRect(block, 4, 4)
            painter.setPen(QColor(theme.TEXT))
            if painter.fontMetrics().horizontalAdvance(GRADES[grade]) <= block.width():
                area = QRect(int(block.left()), 0, int(block.width()), 22)
                paint_text(painter, area, GRADES[grade], Qt.AlignmentFlag.AlignHCenter)
        painter.setPen(QColor(theme.TEXT_MUTED))
        right = -100.0
        for edge in edges:
            middle = 10 + float(edge) * unit
            if middle - right >= 30 or edge == 10:
                area = QRect(int(middle) - 20, 40, 40, 22)
                painter.drawText(area, Qt.AlignmentFlag.AlignCenter, format_score(Fraction(edge)))
                right = middle


class SettingsPage(QWidget):
    back = Signal()
    restored = Signal()
    open_demo = Signal(bool)  # True là tạo lại từ đầu

    def __init__(self, database: Database, exams, busy: Callable[[], bool], demo: bool = False):
        super().__init__()
        self.db = database
        self.exams = exams
        self._busy = busy

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 0, 4, 0)
        outer.setSpacing(0)
        header = PageHeader("Cài đặt", "Mức điểm, tên đơn vị, âm thanh và sao lưu dữ liệu")
        header.back.connect(self.back)
        outer.addWidget(header)

        content = QWidget()
        grid = QGridLayout(content)
        grid.setContentsMargins(4, 0, 4, 0)
        grid.setSpacing(0)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        side = QVBoxLayout()
        side.setSpacing(0)
        side.addWidget(self._unit_panel())
        side.addWidget(self._sound_panel())
        side.addStretch()
        grid.addWidget(self._grades_panel(), 0, 0)
        grid.addLayout(side, 0, 1)
        # Khi xem dữ liệu mẫu thì ẩn phần sao lưu, tránh phục hồi dữ liệu thật vào nhầm chỗ.
        backup = self._backup_panel()
        backup.setHidden(demo)
        grid.addWidget(backup, 1, 0, 1, 2)
        grid.addWidget(self._demo_panel(demo), 2, 0, 1, 2)
        grid.setRowStretch(3, 1)
        self.area = area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(content)
        outer.addWidget(area, 1)

    @staticmethod
    def _panel(icon: str, title: str, text: str) -> Panel:
        panel = Panel(padding=18)
        panel.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row = QHBoxLayout()
        row.setSpacing(10)
        mark = label()
        mark.setPixmap(icons.pixmap(icon, theme.ACCENT_DARK, 20))
        row.addWidget(mark)
        row.addWidget(label(title, "heading"), 1)
        panel.body.addLayout(row)
        panel.body.addWidget(label(text, "muted", wrap=True))
        return panel

    def _grades_panel(self) -> Panel:
        panel = self._panel(
            "sliders-horizontal",
            "Mức điểm xếp loại",
            "Thang điểm 10. Áp dụng cho đợt tạo từ lúc này, đợt đã tạo giữ mức điểm cũ.",
        )
        marks = self.exams.thresholds()
        self.steppers = {}
        for grade, value in (
            (EXCELLENT, marks.excellent),
            (GOOD, marks.good),
            (PASSED, marks.passed),
        ):
            row = QHBoxLayout()
            row.setSpacing(10)
            icon, color, background = GRADE_STYLES[grade]
            mark = label()
            mark.setPixmap(icons.pixmap(icon, color, 16))
            mark.setFixedSize(30, 30)
            mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
            mark.setStyleSheet(f"background: {background}; border-radius: 15px;")
            row.addWidget(mark)
            row.addWidget(label(f"{GRADES[grade]} từ", "label"), 1)
            stepper = ScoreStepper(f"Điểm mức {GRADES[grade].lower()}", value)
            stepper.changed.connect(self._marks_changed)
            self.steppers[grade] = stepper
            row.addWidget(stepper)
            row.addWidget(label("điểm", "muted"))
            panel.body.addLayout(row)
        self.scale = GradeScale()
        panel.body.addWidget(self.scale)
        self.marks_error = label("", "error", wrap=True)
        panel.body.addWidget(self.marks_error)
        panel.body.addStretch()
        foot = QHBoxLayout()
        foot.addWidget(button("Mặc định 8, 7, 5", "rotate-ccw", on_click=self.reset_marks))
        foot.addStretch()
        self.marks_button = button("Lưu mức điểm", "save", "primary", self.save_marks)
        foot.addWidget(self.marks_button)
        panel.body.addLayout(foot)
        return panel

    def _unit_panel(self) -> Panel:
        panel = self._panel(
            "building-2",
            "Tên đơn vị",
            "In ở đầu đề, phiếu trả lời và báo cáo. Vẫn sửa được khi tạo từng đợt.",
        )
        row = QHBoxLayout()
        self.unit = QLineEdit()
        self.unit.setMaxLength(MAX_UNIT_LENGTH)
        self.unit.setPlaceholderText("Ví dụ: Đại đội …, Tiểu đoàn …")
        self.unit.setAccessibleName("Tên đơn vị")
        self.unit.textChanged.connect(self._unit_changed)
        self.unit.returnPressed.connect(self.save_unit)
        row.addWidget(self.unit, 1)
        self.unit_button = button("Lưu", "save", "primary", self.save_unit)
        row.addWidget(self.unit_button)
        panel.body.addLayout(row)
        return panel

    def _sound_panel(self) -> Panel:
        panel = self._panel(
            "volume-2", "Âm thanh", "Tiếng khi bấm nút, mở hộp thoại và báo kết quả."
        )
        self.sound_box = QCheckBox("Bật âm thanh")
        self.sound_box.clicked.connect(self._set_sound)
        panel.body.addWidget(self.sound_box)
        panel.body.addStretch()
        return panel

    def _demo_panel(self, demo: bool) -> Panel:
        panel = self._panel(
            "layers",
            "Dữ liệu mẫu",
            "40 chiến sĩ giả, 300 câu hỏi mẫu đã duyệt, 4 đợt đã chấm, 1 đợt chờ chấm có sẵn ảnh. "
            "Dữ liệu mẫu nằm riêng, không đụng đến dữ liệu của bạn.",
        )
        row = QHBoxLayout()
        text, icon = ("Tạo lại dữ liệu mẫu", "rotate-ccw") if demo else ("Xem dữ liệu mẫu", "eye")
        row.addWidget(button(text, icon, on_click=lambda: self.open_demo.emit(demo)))
        if demo:
            row.addWidget(
                button("Mở đề, phiếu và ảnh mẫu", "folder-open", on_click=self._open_samples)
            )
        row.addStretch()
        panel.body.addLayout(row)
        return panel

    def _backup_panel(self) -> Panel:
        panel = self._panel(
            "archive-restore",
            "Sao lưu và phục hồi",
            "Bản sao lưu gồm danh sách, câu hỏi, các đợt, kết quả và ảnh phiếu trong một tệp. "
            "Nên chép tệp này sang USB hoặc máy khác.",
        )
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(button("Sao lưu ngay", "save", "primary", self.backup))
        row.addWidget(button("Phục hồi từ tệp", "archive-restore", on_click=self.restore))
        row.addWidget(button("Mở thư mục dữ liệu", "folder-open", on_click=self._open_folder))
        row.addStretch()
        panel.body.addLayout(row)
        self.backup_note = label("", "muted", wrap=True)
        panel.body.addWidget(self.backup_note)
        return panel

    # --- Nạp và lưu ---

    def on_show(self) -> None:
        self._load_marks(self.exams.thresholds())
        self.unit.setText(self.db.get_setting("exam_unit"))
        self._unit_changed()
        self.sound_box.setChecked(sound.is_enabled())
        self._show_backups()

    def reset(self) -> None:
        self.area.verticalScrollBar().setValue(0)

    def may_leave(self) -> bool:
        changed = [
            name
            for name, dirty in (
                ("mức điểm xếp loại", self._marks() != self.exams.thresholds()),
                ("tên đơn vị", self.unit_button.isEnabled()),
            )
            if dirty
        ]
        if not changed:
            return True
        text = f"Bạn đã sửa {' và '.join(changed)} nhưng chưa bấm Lưu."
        return dialogs.confirm(self, "leave", "Bỏ thay đổi chưa lưu?", text, "Bỏ thay đổi", "Ở lại")

    def _marks(self) -> Thresholds:
        return Thresholds(*(self.steppers[grade].value() for grade in (EXCELLENT, GOOD, PASSED)))

    def _load_marks(self, marks: Thresholds) -> None:
        for grade, value in (
            (EXCELLENT, marks.excellent),
            (GOOD, marks.good),
            (PASSED, marks.passed),
        ):
            self.steppers[grade].set_value(value)
        self._marks_changed()

    def _marks_changed(self) -> None:
        marks = self._marks()
        errors = marks.errors()
        self.marks_error.setText(errors[0] if errors else "")
        if not errors:
            self.scale.set_marks(marks)
        self.marks_button.setEnabled(not errors and marks != self.exams.thresholds())

    def reset_marks(self) -> None:
        self._load_marks(Thresholds())

    def save_marks(self) -> None:
        self.exams.set_thresholds(self._marks())
        self._marks_changed()
        dialogs.toast(self, "Đã lưu mức điểm xếp loại")

    def _unit_text(self) -> str:
        return " ".join(self.unit.text().split())

    def _unit_changed(self) -> None:
        self.unit_button.setEnabled(self._unit_text() != self.db.get_setting("exam_unit"))

    def save_unit(self) -> None:
        if self.unit_button.isEnabled():
            self.db.set_setting("exam_unit", self._unit_text())
            self._unit_changed()
            dialogs.toast(self, "Đã lưu tên đơn vị")

    def _set_sound(self, on: bool) -> None:
        sound.set_enabled(on)
        self.db.set_setting("sound", "1" if on else "0")
        sound.play("info")

    # --- Sao lưu ---

    def _show_backups(self) -> None:
        text = "Mỗi ngày dùng, phần mềm tự lưu một bản không kèm ảnh, giữ 10 bản gần nhất."
        last = self.db.get_setting("last_backup")
        if last:
            text = (
                f"Lần sao lưu gần nhất: {datetime.fromisoformat(last):%H:%M ngày %d/%m/%Y}. {text}"
            )
        else:
            text = f"Chưa sao lưu ra tệp lần nào. {text}"
        self.backup_note.setText(text)

    def _open_samples(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.db.path.parent / FILES)))

    def _open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.db.path.parent)))

    def backup(self) -> None:
        name = f"Sao luu kiem tra nhan thuc {datetime.now():%Y-%m-%d}.zip"
        path, _ = QFileDialog.getSaveFileName(
            self, "Lưu bản sao lưu", str(Path(documents()) / name), "Bản sao lưu (*.zip)"
        )
        if path:
            self.save_to(Path(path))

    def save_to(self, path: Path) -> None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            images = save_backup(self.db, path)
        except OSError:
            logging.exception("Không sao lưu được")
            images = None
        finally:
            QApplication.restoreOverrideCursor()
        if images is None:
            text = "Kiểm tra ổ đĩa còn chỗ trống và có quyền ghi, rồi thử lại."
            dialogs.inform(self, "error", "Chưa sao lưu được", text)
            return
        self.db.set_setting("last_backup", datetime.now().isoformat(timespec="seconds"))
        self._show_backups()
        dialogs.inform(
            self, "success", "Đã sao lưu", f"Dữ liệu và {images} ảnh phiếu nằm ở:\n{path}"
        )

    def restore(self) -> None:
        if self._busy():
            text = "Phần mềm đang đọc ảnh phiếu. Hãy đợi đọc xong rồi phục hồi."
            dialogs.inform(self, "warning", "Chưa phục hồi được", text)
            return
        path, _ = QFileDialog.getOpenFileName(self, "Chọn bản sao lưu", documents(), BACKUP_FILTER)
        if path:
            self.restore_from(Path(path))

    def _confirm_restore(self, soldiers: int, exams: int) -> bool:
        text = (
            f"Bản sao lưu có {soldiers} chiến sĩ và {exams} đợt kiểm tra. Toàn bộ dữ liệu hiện tại "
            "sẽ được thay thế. Phần mềm tự lưu lại dữ liệu hiện tại trước khi thay."
        )
        return dialogs.confirm(self, "warning", "Phục hồi dữ liệu?", text, "Phục hồi")

    def restore_from(self, path: Path) -> None:
        try:
            done = restore_backup(self.db, path, self._confirm_restore)
        except ValueError as error:
            dialogs.inform(self, "error", "Không phục hồi được", str(error))
            return
        except OSError:
            logging.exception("Không phục hồi được")
            text = (
                "Kiểm tra ổ đĩa còn chỗ trống và không mở ảnh phiếu ở phần mềm khác, rồi thử lại."
            )
            dialogs.inform(self, "error", "Không phục hồi được", text)
            return
        if not done:
            return
        sound.set_enabled(self.db.get_setting("sound", "1") == "1")
        self.restored.emit()
        self.on_show()
        text = "Dữ liệu trước khi phục hồi nằm trong thư mục backups, dùng lại được khi cần."
        dialogs.inform(self, "success", "Đã phục hồi dữ liệu", text)
