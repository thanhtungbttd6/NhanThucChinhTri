"""Hộp thoại của trang Thống kê: lịch sử một người và lựa chọn của một câu hỏi."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from app.core.grading import BLANK, DONE, GRADES, MULTIPLE, RESULT_STATUSES, format_score
from app.core.questions import LETTERS, LEVELS
from app.core.statistics import Attempt, Person, QuestionStat, format_percent
from app.ui import icons, theme
from app.ui.charts import ScoreLine
from app.ui.dialogs import OverlayDialog
from app.ui.forms import dialog_title
from app.ui.pages.scan_dialogs import GRADE_STYLES
from app.ui.table import RowDelegate, RowModel, RowTable, paint_pill, paint_text
from app.ui.widgets import button, label

HISTORY_COLUMNS = (
    ("STT", None, 56),
    ("Đợt kiểm tra", None, 240),
    ("Ngày", None, 116),
    ("Đúng", None, 84),
    ("Điểm", None, 76),
    ("Xếp loại", None, 140),
)


class HistoryDelegate(RowDelegate):
    row_height = 44

    @staticmethod
    def _is_actions(index) -> bool:
        return False

    def paint_cell(self, painter: QPainter, option, index, attempt) -> None:
        area = option.rect.adjusted(12, 0, -8, 0)
        if index.column() == len(HISTORY_COLUMNS) - 1:
            if attempt.result.status == DONE:
                icon, color, background = GRADE_STYLES[attempt.grade]
                paint_pill(painter, area, index.data(), color, background, icon)
                return
            painter.setPen(QColor(theme.TEXT_MUTED))
        paint_text(painter, area, index.data())


def _history_cells(row: int, attempt: Attempt) -> tuple[str, ...]:
    exam, result = attempt.exam, attempt.result
    marks = ("", "", RESULT_STATUSES[result.status])
    if result.status == DONE:
        marks = (
            f"{result.correct}/{result.question_count}",
            format_score(result.score),
            GRADES[attempt.grade],
        )
    return (str(row + 1), exam.name, f"{exam.exam_date:%d/%m/%Y}", *marks)


class PersonDialog(OverlayDialog):
    """Điểm qua các đợt của một người."""

    def __init__(self, parent, person: Person):
        super().__init__(parent, 800)
        self.setWindowTitle("Lịch sử kiểm tra")
        done = person.done
        text = f"{person.unit}, đã thi {len(done)} trên {len(person.attempts)} đợt"
        if done:
            text += f", điểm trung bình {format_score(person.average)}"
        dialog_title(self.body, person.full_name, text)
        if len(done) > 1:
            self.body.addWidget(
                ScoreLine(
                    [
                        (
                            f"{a.exam.exam_date:%d/%m/%y}",
                            f"{a.exam.name}\n{format_score(a.result.score)} điểm, "
                            f"{GRADES[a.grade].lower()}",
                            a.result.score,
                        )
                        for a in done
                    ]
                )
            )
        self.model = RowModel(HISTORY_COLUMNS, _history_cells)
        self.model.set_rows(list(reversed(person.attempts)))
        table = RowTable(self.model, HistoryDelegate(), 1)
        table.setSelectionMode(RowTable.SelectionMode.NoSelection)
        table.horizontalHeader().setSortIndicatorShown(False)
        room = parent.window().height() - (480 if len(done) > 1 else 290)
        table.setFixedHeight(max(134, min(46 + 44 * len(person.attempts), room)))
        self.body.addWidget(table)
        foot = QHBoxLayout()
        foot.addStretch()
        close = button("Đóng", kind="primary", on_click=self.accept)
        close.setDefault(True)
        foot.addWidget(close)
        self.body.addLayout(foot)


class ChoiceBar(QWidget):
    """Tỷ lệ người chọn một phương án."""

    def __init__(self, count: int, total: int, right: bool):
        super().__init__()
        self._count, self._total, self._right = count, total, right
        self.setFixedHeight(8)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.BORDER))
        painter.drawRoundedRect(self.rect(), 4, 4)
        if self._count:
            width = max(8.0, self.width() * self._count / self._total)
            painter.setBrush(QColor(theme.MOSS if self._right else theme.ACCENT))
            painter.drawRoundedRect(QRectF(0, 0, width, 8), 4, 4)


class QuestionStatDialog(OverlayDialog):
    """Bao nhiêu người chọn từng phương án của một câu."""

    def __init__(self, parent, stat: QuestionStat):
        super().__init__(parent, 720)
        question = stat.question
        self.setWindowTitle("Kết quả câu hỏi")
        dialog_title(
            self.body,
            f"Đúng {format_percent(stat.rate)}",
            f"{question.topic}, {LEVELS[question.level].lower()}. "
            f"{stat.correct} trên {stat.total} người trả lời đúng.",
        )
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 6, 0)
        column.setSpacing(8)
        column.addWidget(label(question.content, "heading", wrap=True))
        for letter, text in zip(LETTERS, question.options, strict=True):
            column.addWidget(self._option(stat, letter, text))
        column.addStretch()
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(content)
        margins = self.body.contentsMargins()
        width = self.panel.width() - margins.left() - margins.right()
        area.setFixedHeight(min(column.heightForWidth(width), parent.window().height() - 260))
        self.body.addWidget(area)
        foot = QHBoxLayout()
        blank, multiple = stat.choices[BLANK], stat.choices[MULTIPLE]
        foot.addWidget(label(f"Bỏ trống: {blank} người. Tô nhiều ô: {multiple} người.", "muted"))
        foot.addStretch()
        close = button("Đóng", kind="primary", on_click=self.accept)
        close.setDefault(True)
        foot.addWidget(close)
        self.body.addLayout(foot)

    @staticmethod
    def _option(stat: QuestionStat, letter: str, text: str) -> QFrame:
        right = letter == stat.question.answer
        count = stat.choices[letter]
        frame = QFrame()
        frame.setProperty("role", "answer" if right else "option")
        column = QVBoxLayout(frame)
        column.setContentsMargins(14, 10, 14, 12)
        column.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(10)
        if right:
            mark = label()
            mark.setPixmap(icons.pixmap("circle-check", theme.MOSS, 18))
            mark.setToolTip("Đáp án đúng")
            row.addWidget(mark)
        row.addWidget(label(text, wrap=True), 1)
        row.addWidget(label(f"{count} người", "label"))
        column.addLayout(row)
        column.addWidget(ChoiceBar(count, stat.total, right))
        return frame
