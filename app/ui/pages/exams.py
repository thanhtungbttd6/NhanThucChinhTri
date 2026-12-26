"""Danh sách các đợt kiểm tra đã tạo."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QStackedWidget, QVBoxLayout, QWidget

from app.core.exams import Exam
from app.core.vietnamese import contains_words, text_key
from app.ui import dialogs, icons, theme
from app.ui.pages.exam_dialogs import ExamViewDialog, RenameDialog, export_exam
from app.ui.table import EmptyState, RowDelegate, RowModel, RowTable, paint_pill, paint_text
from app.ui.widgets import SHADOW_MARGIN, PageHeader, Panel, button, label

COLUMNS = (
    ("STT", None, 56),
    ("Tên đợt", "name", 280),
    ("Ngày kiểm tra", "date", 128),
    ("Người dự", "people", 104),
    ("Số câu", "questions", 90),
    ("Chấm phiếu", "graded", 184),
    ("Mã đề", "variants", 88),
    ("Thao tác", None, 218),
)
NAME, GRADED, VARIANTS = 1, 5, 6
SORT_KEYS = {
    "name": lambda e: text_key(e.name),
    "date": lambda e: (e.exam_date, e.id),
    "people": lambda e: e.participant_count,
    "questions": lambda e: e.question_count,
    "graded": lambda e: (e.finished, e.graded_count / e.participant_count),
    "variants": lambda e: e.variant_count,
}

# chưa chấm, đang chấm, đã chấm xong: (icon, màu chữ, màu nền)
_GRADING_STYLES = (
    ("x", theme.DANGER, theme.DANGER_SOFT),
    ("pencil", theme.WARNING, theme.WARNING_SOFT),
    ("check", theme.MOSS, theme.MOSS_SOFT),
)


class ExamDelegate(RowDelegate):
    actions = (
        ("view", "eye", "Xem người dự và phiếu"),
        ("scan", "camera", "Chấm phiếu"),
        ("print", "printer", "Tải tệp in"),
        ("rename", "pencil", "Đổi tên"),
        ("delete", "trash-2", "Xóa"),
    )
    row_height = 54

    def paint_cell(self, painter: QPainter, option, index, exam: Exam) -> None:
        area = option.rect.adjusted(12, 0, -8, 0)
        if index.column() == NAME:
            font = QFont(option.font)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
        if index.column() == VARIANTS:
            paint_pill(painter, area, index.data(), theme.MOSS, theme.MOSS_SOFT)
        elif index.column() == GRADED:
            icon, color, background = _GRADING_STYLES[bool(exam.graded_count) + exam.finished]
            paint_pill(painter, area, index.data(), color, background, icon)
        else:
            paint_text(painter, area, index.data())


def _grading_text(exam: Exam) -> str:
    if exam.finished:
        return f"Đã chấm {exam.graded_count}/{exam.participant_count}"
    if exam.graded_count:
        return f"Đang chấm {exam.graded_count}/{exam.participant_count}"
    return "Chưa chấm"


def _cells(row: int, exam: Exam) -> tuple[str, ...]:
    return (
        str(row + 1),
        exam.name,
        f"{exam.exam_date:%d/%m/%Y}",
        f"{exam.participant_count} người",
        f"{exam.question_count} câu",
        _grading_text(exam),
        f"{exam.variant_count} mã",
        "",
    )


class ExamsPage(QWidget):
    back = Signal()
    create = Signal()
    grade = Signal(int)

    def __init__(self, repository):
        super().__init__()
        self.repo = repository
        self._all: list[Exam] = []
        self._sort = ("date", True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 0, 4, 0)
        outer.setSpacing(0)
        header = PageHeader(
            "Đợt kiểm tra",
            "Các đợt đã tạo, đề và phiếu trả lời",
            button("Tạo đợt kiểm tra", "plus", "primary", self.create.emit),
        )
        header.back.connect(self.back)
        outer.addWidget(header)
        panel = Panel(padding=0)
        panel.body.setSpacing(0)
        panel.body.setContentsMargins(*[SHADOW_MARGIN + 1] * 4)
        outer.addWidget(panel, 1)
        filters = QHBoxLayout()
        filters.setContentsMargins(16, 16, 16, 12)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Tìm tên đợt, đơn vị, ngày…")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(
            icons.icon("search", theme.TEXT_MUTED), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search.textChanged.connect(self._apply)
        filters.addWidget(self.search)
        panel.body.addLayout(filters)

        self.model = RowModel(COLUMNS, _cells)
        self.table = RowTable(self.model, ExamDelegate(), NAME)
        self.table.delegate.triggered.connect(self._act)
        self.table.opened.connect(lambda row: self.view(self.model.rows[row]))
        self.table.sorted.connect(self._sort_by)
        self.create_button = button("Tạo đợt đầu tiên", "plus", "primary", self.create.emit)
        self.empty = EmptyState("exam", self.create_button)
        self.content = QStackedWidget()
        self.content.addWidget(self.table)
        self.content.addWidget(self.empty)
        panel.body.addWidget(self.content, 1)
        self.status = label("", "muted")
        self.status.setContentsMargins(20, 0, 20, 0)
        self.status.setFixedHeight(48)
        panel.body.addWidget(self.status)
        QShortcut(QKeySequence.StandardKey.Find, self, self.search.setFocus)
        for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            QShortcut(
                QKeySequence(key),
                self.table,
                self._view_current,
                context=Qt.ShortcutContext.WidgetShortcut,
            )

    def reset(self) -> None:
        """Về mặc định: không tìm kiếm, đợt mới nhất ở trên."""
        self._sort = ("date", True)
        self.search.clear()
        self.table.restore()

    def on_show(self) -> None:
        self.reload()
        self.table.setFocus()

    def reload(self, focus_id: int | None = None) -> None:
        self._all = self.repo.exams()
        self._apply()
        if focus_id is not None:
            self.table.reveal(focus_id)

    def _apply(self) -> None:
        keyword = self.search.text()
        rows = [
            e
            for e in self._all
            if contains_words(f"{e.name} {e.unit} {e.exam_date:%d/%m/%Y}", keyword)
        ]
        field, descending = self._sort
        self.model.set_rows(sorted(rows, key=SORT_KEYS[field], reverse=descending))
        column = next(i for i, c in enumerate(COLUMNS) if c[1] == field)
        self.table.show_sort(column, descending)
        total = len(self._all)
        self.create_button.setVisible(not total)
        if total:
            self.empty.set_text("Không tìm thấy đợt phù hợp", "Thử từ khóa khác.")
        else:
            self.empty.set_text(
                "Chưa có đợt kiểm tra nào",
                "Tạo đợt để rút câu hỏi, sinh mã đề và in phiếu trả lời cho từng người.",
            )
        self.content.setCurrentWidget(self.table if rows else self.empty)
        found = f"Tìm thấy {len(rows)} trong {total} đợt"
        self.status.setText(found if keyword.strip() else f"Tổng số {total} đợt kiểm tra")

    def _sort_by(self, column: int) -> None:
        field = COLUMNS[column][1]
        if field:
            self._sort = (field, field == self._sort[0] and not self._sort[1])
        self._apply()

    def _act(self, name: str, row: int) -> None:
        action = {
            "view": self.view,
            "scan": lambda exam: self.grade.emit(exam.id),
            "print": self.export,
            "rename": self.rename,
            "delete": self.delete,
        }[name]
        action(self.model.rows[row])

    def _view_current(self) -> None:
        index = self.table.currentIndex()
        if index.isValid():
            self.view(self.model.rows[index.row()])

    def announce(self, exam_id: int) -> None:
        """Báo vừa tạo xong và mời tải tệp in."""
        self.search.clear()
        self.reload(exam_id)
        exam = next(e for e in self._all if e.id == exam_id)
        text = (
            f"{exam.name}: {exam.participant_count} người, {exam.variant_count} mã đề. "
            "Có thể tải tệp in ngay hoặc tải sau ở danh sách này."
        )
        if dialogs.confirm(self, "success", "Đã tạo đợt kiểm tra", text, "Tải tệp in", "Để sau"):
            self.export(exam)

    def view(self, exam: Exam) -> None:
        dialog = ExamViewDialog(self, self.repo, exam)
        dialog.exec()
        if dialog.export_requested:
            self.export(exam)

    def export(self, exam: Exam) -> None:
        export_exam(self, self.repo, exam)

    def rename(self, exam: Exam) -> None:
        if RenameDialog(self, self.repo, exam).exec():
            self.reload(exam.id)
            dialogs.toast(self, "Đã đổi tên đợt kiểm tra")

    def delete(self, exam: Exam) -> None:
        text = (
            f"{exam.name}\nĐề, mã đề, phiếu và kết quả của {exam.participant_count} người "
            "sẽ bị xóa. Phiếu đã in của đợt này sẽ không chấm được nữa."
        )
        if dialogs.confirm(self, "delete", "Xóa đợt kiểm tra này?", text, "Xóa"):
            self.repo.delete([exam.id])
            self.reload()
            dialogs.toast(self, "Đã xóa đợt kiểm tra", "delete")
