"""Thống kê: tổng quan một đợt, câu hay sai, lịch sử từng người và báo cáo Excel."""

import re
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QBoxLayout,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.exams import Exam
from app.core.grading import GRADES, format_score
from app.core.questions import LEVELS
from app.core.statistics import (
    Attempt,
    Person,
    QuestionStat,
    correct_rates,
    format_percent,
    group_people,
    summarize,
    summarize_units,
    tally_questions,
)
from app.core.vietnamese import contains_words, name_key, text_key
from app.exporters.report_excel import write_report
from app.ui import dialogs, icons, theme
from app.ui.charts import (
    GradeBar,
    GradeLegend,
    RateChart,
    RateRow,
    TrendChart,
    TrendPoint,
    UnitChart,
)
from app.ui.forms import EXCEL_FILTER, documents, fill_filter
from app.ui.pages.scan_dialogs import GRADE_STYLES
from app.ui.pages.stats_dialogs import PersonDialog, QuestionStatDialog
from app.ui.table import EmptyState, RowDelegate, RowModel, RowTable, paint_pill, paint_text
from app.ui.widgets import SHADOW_MARGIN, PageHeader, Panel, button, label

TREND_LIMIT = 8
OVERVIEW, QUESTIONS, PEOPLE = range(3)
VIEWS = (("Tổng quan", "chart-column"), ("Câu hay sai", "target"), ("Từng người", "history"))

QUESTION_COLUMNS = (
    ("STT", None, 56),
    ("Câu hỏi", "content", 400),
    ("Chủ đề", "topic", 214),
    ("Mức độ", "level", 120),
    ("Đúng", "correct", 90),
    ("Tỷ lệ đúng", "rate", 180),
    ("Thao tác", None, 90),
)
QUESTION_KEYS = {
    "content": lambda s: text_key(s.question.content),
    "topic": lambda s: (text_key(s.question.topic), s.rate or 0),
    "level": lambda s: (s.question.level, s.rate or 0),
    "correct": lambda s: s.correct,
    "rate": lambda s: s.rate or 0,
}
PERSON_COLUMNS = (
    ("STT", None, 56),
    ("Họ và tên", "name", 240),
    ("Đơn vị", "unit", 132),
    ("Đã thi", "done", 92),
    ("Điểm TB", "average", 100),
    ("Gần nhất", "latest", 104),
    ("Xếp loại", "grade", 136),
    ("Không đạt", "failed", 108),
    ("Thao tác", None, 90),
)
PERSON_KEYS = {
    "name": lambda p: name_key(p.full_name),
    "unit": lambda p: (text_key(p.unit), name_key(p.full_name)),
    "done": lambda p: len(p.done),
    "average": lambda p: -1 if p.average is None else p.average,
    "latest": lambda p: p.latest.result.score if p.latest else -1,
    "grade": lambda p: list(GRADES).index(p.latest.grade) if p.latest else len(GRADES),
    "failed": lambda p: p.failed,
}


def _question_cells(row: int, stat: QuestionStat) -> tuple[str, ...]:
    question = stat.question
    return (
        str(row + 1),
        question.content,
        question.topic,
        LEVELS[question.level],
        f"{stat.correct}/{stat.total}",
        format_percent(stat.rate),
        "",
    )


def _person_cells(row: int, person: Person) -> tuple[str, ...]:
    marks = ("–", "–", "Chưa có điểm")
    if person.latest:
        marks = (
            format_score(person.average),
            format_score(person.latest.result.score),
            GRADES[person.latest.grade],
        )
    done = f"{len(person.done)}/{len(person.attempts)} đợt"
    failed = f"{person.failed} lần" if person.failed else ""
    return (str(row + 1), person.full_name, person.unit, done, *marks, failed, "")


class QuestionStatDelegate(RowDelegate):
    actions = (("view", "eye", "Xem lựa chọn từng phương án"),)
    row_height = 48

    def paint_cell(self, painter: QPainter, option, index, stat: QuestionStat) -> None:
        area = option.rect.adjusted(12, 0, -8, 0)
        if QUESTION_COLUMNS[index.column()][1] == "rate" and stat.total:
            track = QRectF(area.left() + 62, area.center().y() - 3, area.width() - 70, 8)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.BORDER))
            painter.drawRoundedRect(track, 4, 4)
            if stat.correct:
                track.setWidth(max(8.0, track.width() * float(stat.rate)))
                painter.setBrush(QColor(theme.ACCENT))
                painter.drawRoundedRect(track, 4, 4)
            painter.setPen(QColor(theme.TEXT))
        paint_text(painter, area, index.data())


class PersonDelegate(RowDelegate):
    actions = (("view", "history", "Xem lịch sử các đợt"),)
    row_height = 48

    def paint_cell(self, painter: QPainter, option, index, person: Person) -> None:
        area = option.rect.adjusted(12, 0, -8, 0)
        field = PERSON_COLUMNS[index.column()][1]
        if field == "grade" and person.latest:
            icon, color, background = GRADE_STYLES[person.latest.grade]
            paint_pill(painter, area, index.data(), color, background, icon)
            return
        if field == "grade":
            painter.setPen(QColor(theme.TEXT_MUTED))
        elif field == "average":
            font = QFont(option.font)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
        paint_text(painter, area, index.data())


class RowsView(QWidget):
    """Bảng có sắp xếp, hoặc lời nhắc khi không có dòng nào."""

    opened = Signal(object)

    def __init__(self, columns, cells, delegate, keys, sort: tuple[str, bool]):
        super().__init__()
        self._columns, self._keys = columns, keys
        self._default = self._sort = sort
        self._rows: list = []
        self.model = RowModel(columns, cells)
        self.table = RowTable(self.model, delegate, 1)
        delegate.triggered.connect(lambda _, row: self._open(row))
        self.table.opened.connect(self._open)
        self.table.sorted.connect(self.sort_by)
        for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            QShortcut(
                QKeySequence(key),
                self.table,
                lambda: self._open(self.table.currentIndex().row()),
                context=Qt.ShortcutContext.WidgetShortcut,
            )
        self.empty = EmptyState("stats")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty)
        layout.addWidget(self.stack)

    def _open(self, row: int) -> None:
        if 0 <= row < len(self.model.rows):
            self.opened.emit(self.model.rows[row])

    def reset(self) -> None:
        self._sort = self._default
        self.table.restore()

    def set_rows(self, rows: list) -> None:
        self._rows = rows
        field, descending = self._sort
        self.model.set_rows(sorted(rows, key=self._keys[field], reverse=descending))
        column = next(i for i, c in enumerate(self._columns) if c[1] == field)
        self.table.show_sort(column, descending)
        self.stack.setCurrentWidget(self.table if rows else self.empty)

    def sort_by(self, column: int) -> None:
        field = self._columns[column][1]
        if field:
            current, descending = self._sort
            if field != current:
                self._sort = (field, False)
            else:
                self._sort = self._default if descending else (field, True)
        self.set_rows(self._rows)


class Overview(QScrollArea):
    """Các biểu đồ của một đợt. Màn hình hẹp thì xếp một cột."""

    exam_chosen = Signal(int)

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(4, 0, 4, 0)
        column.setSpacing(0)

        result = self._panel("Kết quả chung")
        numbers = QGridLayout()
        numbers.setHorizontalSpacing(18)
        numbers.setVerticalSpacing(0)
        self.numbers = {"rate": label("", "figure")}
        self.numbers["rate"].setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        numbers.addWidget(self.numbers["rate"], 0, 0)
        numbers.addWidget(label("Tỷ lệ đạt", "muted"), 1, 0)
        for key, name in (
            ("done", "Đã chấm"),
            ("average", "Điểm trung bình"),
            ("absent", "Chưa nộp"),
        ):
            self.numbers[key] = label("", "number")
            column_index = numbers.columnCount()
            bottom = Qt.AlignmentFlag.AlignBottom
            numbers.addWidget(self.numbers[key], 0, column_index, alignment=bottom)
            numbers.addWidget(label(name, "muted"), 1, column_index)
        numbers.setColumnStretch(numbers.columnCount(), 1)
        result.body.addLayout(numbers)
        self.note = label("", "muted", wrap=True)
        result.body.addWidget(self.note)
        result.body.addStretch()
        self.bar, self.legend = GradeBar(), GradeLegend()
        result.body.addWidget(self.bar)
        result.body.addWidget(self.legend)

        trend = self._panel("Tỷ lệ đạt qua các đợt")
        self.trend = TrendChart()
        self.trend.clicked.connect(self.exam_chosen)
        trend.body.addWidget(self.trend, 1)

        units = self._panel("Theo đơn vị")
        self.units = UnitChart()
        units.body.addWidget(self.units)
        units.body.addWidget(label("Con số cuối dòng là tỷ lệ đạt của đơn vị.", "muted"))
        units.body.addSpacing(6)
        units.body.addWidget(label("Trả lời đúng theo mức độ", "heading"))
        self.levels = RateChart("Tỷ lệ trả lời đúng theo mức độ")
        units.body.addWidget(self.levels)
        units.body.addStretch()

        topics = self._panel("Trả lời đúng theo chủ đề")
        self.topics = RateChart("Tỷ lệ trả lời đúng theo chủ đề")
        topics.body.addWidget(self.topics)
        topics.body.addStretch()

        self._pairs = []
        for left, right in ((result, trend), (units, topics)):
            pair = QBoxLayout(QBoxLayout.Direction.LeftToRight)
            pair.setSpacing(0)
            pair.addWidget(left, 1)
            pair.addWidget(right, 1)
            column.addLayout(pair)
            self._pairs.append(pair)
        column.addStretch()
        self.setWidget(content)

    @staticmethod
    def _panel(title: str) -> Panel:
        panel = Panel(padding=18)
        panel.body.addWidget(label(title, "heading"))
        policy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        panel.setSizePolicy(policy)
        return panel

    def resizeEvent(self, event) -> None:
        wide = self.width() >= 900
        direction = QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom
        for pair in self._pairs:
            pair.setDirection(direction)
        super().resizeEvent(event)

    def show_exam(
        self, exam: Exam, attempts: list[Attempt], stats: list[QuestionStat], exams: list[Exam]
    ) -> None:
        groups = {e.id: [] for e in exams}
        for attempt in attempts:
            groups[attempt.exam.id].append(attempt.result)
        results = groups[exam.id]
        total = summarize(results, exam.thresholds)
        self.numbers["rate"].setText(format_percent(total.pass_rate))
        self.numbers["done"].setText(f"{total.done}/{total.participants}")
        self.numbers["average"].setText(
            "–" if total.average is None else format_score(total.average)
        )
        self.numbers["absent"].setText(str(total.absent))
        marks = exam.thresholds
        notes = [
            f"Giỏi từ {format_score(marks.excellent)}, khá từ {format_score(marks.good)}, "
            f"đạt từ {format_score(marks.passed)} điểm."
        ]
        if total.review:
            notes.append(f"Còn {total.review} phiếu chờ xem lại, chưa tính vào thống kê.")
        self.note.setText(" ".join(notes))
        self.bar.set_grades(total.grades)
        self.legend.set_grades(total.grades)
        self.units.set_units(summarize_units(results, exam.thresholds))

        summaries = [(e, summarize(groups[e.id], e.thresholds)) for e in reversed(exams)]
        graded = [(e, s) for e, s in summaries if s.done or e.id == exam.id]
        place = next(i for i, (e, _) in enumerate(graded) if e.id == exam.id)
        end = max(place + 1, len(graded)) if place >= len(graded) - TREND_LIMIT else place + 1
        self.trend.set_points(
            [
                TrendPoint(e.id, f"{e.exam_date:%d/%m/%y}", f"{e.name}, {e.exam_date:%d/%m/%Y}", s)
                for e, s in graded[max(0, end - TREND_LIMIT) : end]
            ],
            exam.id,
        )
        topics = correct_rates(stats, lambda q: q.topic)
        order = sorted(topics, key=lambda name: (-topics[name][0] / (topics[name][1] or 1), name))
        self.topics.set_rows([RateRow(name, *topics[name]) for name in order])
        levels = correct_rates(stats, lambda q: q.level)
        self.levels.set_rows(
            [RateRow(name, *levels[level]) for level, name in LEVELS.items() if level in levels]
        )


class StatsPage(QWidget):
    back = Signal()
    open_scan = Signal(int)
    open_exams = Signal()

    def __init__(self, exams, results):
        super().__init__()
        self.exams = exams
        self.repo = results
        self.exam_id: int | None = None
        self._exams: list[Exam] = []
        self._attempts: list[Attempt] = []
        self._stats: list[QuestionStat] = []
        self._people: list[Person] = []
        self._updating = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 0, 4, 0)
        outer.setSpacing(0)
        self.export_button = button("Xuất Excel", "file-down", "primary", self.export)
        header = PageHeader(
            "Thống kê", "Kết quả từng đợt, từng đơn vị và từng người", self.export_button
        )
        header.back.connect(self.back)
        outer.addWidget(header)

        self.tools = QWidget()
        tools = QHBoxLayout(self.tools)
        tools.setContentsMargins(24, 10, 24, 0)
        tools.setSpacing(8)
        self.tabs = QButtonGroup(self)
        for index, (name, icon) in enumerate(VIEWS):
            tab = button(name, icon, "chip")
            tab.setCheckable(True)
            self.tabs.addButton(tab, index)
            tools.addWidget(tab)
        self.tabs.button(OVERVIEW).setChecked(True)
        self.tabs.idClicked.connect(self.show_view)
        tools.addStretch()
        self.exam_box = QComboBox()
        self.exam_box.setAccessibleName("Đợt kiểm tra")
        self.exam_box.setMaxVisibleItems(12)
        self.exam_box.setMinimumWidth(420)
        self.exam_box.currentIndexChanged.connect(self._exam_changed)
        tools.addWidget(self.exam_box)
        self.unit_box = QComboBox()
        self.unit_box.setAccessibleName("Lọc theo đơn vị")
        self.unit_box.currentIndexChanged.connect(self._show_people)
        tools.addWidget(self.unit_box)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Tìm họ tên…")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(230)
        self.search.addAction(
            icons.icon("search", theme.TEXT_MUTED), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search.textChanged.connect(self._show_people)
        tools.addWidget(self.search)
        outer.addWidget(self.tools)

        self.overview = Overview()
        self.overview.exam_chosen.connect(self.select_exam)
        self.questions = RowsView(
            QUESTION_COLUMNS,
            _question_cells,
            QuestionStatDelegate(),
            QUESTION_KEYS,
            ("rate", False),
        )
        self.questions.empty.set_text("Chưa có số liệu câu hỏi", "Chấm phiếu của đợt này trước.")
        self.questions.opened.connect(lambda stat: QuestionStatDialog(self, stat).exec())
        self.people = RowsView(
            PERSON_COLUMNS, _person_cells, PersonDelegate(), PERSON_KEYS, ("name", False)
        )
        self.people.empty.set_text("Không có ai phù hợp", "Thử từ khóa khác hoặc bỏ bộ lọc.")
        self.people.opened.connect(lambda person: PersonDialog(self, person).exec())
        self.views = QStackedWidget()
        self.views.addWidget(self.overview)
        for view in (self.questions, self.people):
            panel = Panel(padding=0)
            panel.body.setContentsMargins(*[SHADOW_MARGIN + 1] * 4)
            panel.body.addWidget(view)
            self.views.addWidget(panel)

        self.go_button = button("Chấm phiếu", "camera", "primary", self._go)
        self.empty = EmptyState("stats", self.go_button)
        self.content = QStackedWidget()
        self.content.addWidget(self.views)
        self.content.addWidget(self.empty)
        outer.addWidget(self.content, 1)

    @property
    def exam(self) -> Exam | None:
        return next((e for e in self._exams if e.id == self.exam_id), None)

    def reset(self) -> None:
        """Về mặc định: tổng quan của đợt đã chấm gần nhất."""
        self.exam_id = None
        self.unit_box.setCurrentIndex(0)
        self.search.clear()
        self.questions.reset()
        self.people.reset()
        self.show_view(OVERVIEW)
        self.overview.verticalScrollBar().setValue(0)

    def on_show(self) -> None:
        self._exams = self.exams.exams()
        self._attempts = self.repo.attempts(self._exams)
        self._people = group_people(self._attempts)
        if self.exam is None or not self.exam.graded_count:
            graded = next((e for e in self._exams if e.graded_count), None)
            chosen = graded or (self._exams[0] if self._exams else None)
            self.exam_id = chosen.id if chosen else None
        self._updating = True
        self.exam_box.clear()
        for exam in self._exams:
            text = f"{exam.name}, {exam.exam_date:%d/%m/%Y}"
            self.exam_box.addItem(text if exam.graded_count else f"{text} (chưa chấm)", exam.id)
        self.exam_box.setCurrentIndex(self.exam_box.findData(self.exam_id))
        self._updating = False
        units = sorted({person.unit for person in self._people}, key=text_key)
        fill_filter(self.unit_box, "Tất cả đơn vị", [(unit, unit) for unit in units])
        self._show_people()
        self._show_exam()
        self.show_view(self.tabs.checkedId())

    def show_view(self, index: int) -> None:
        self.tabs.button(index).setChecked(True)
        self.views.setCurrentIndex(index)
        self.exam_box.setVisible(index != PEOPLE)
        self.unit_box.setVisible(index == PEOPLE)
        self.search.setVisible(index == PEOPLE)
        self.export_button.setVisible(index != PEOPLE)

    def _exam_changed(self) -> None:
        if not self._updating:
            self.exam_id = self.exam_box.currentData()
            self._show_exam()

    def select_exam(self, exam_id: int) -> None:
        self.exam_box.setCurrentIndex(self.exam_box.findData(exam_id))

    def _show_exam(self) -> None:
        exam = self.exam
        graded = any(e.graded_count for e in self._exams)
        self.tools.setVisible(graded)
        self.export_button.setEnabled(bool(exam and exam.graded_count))
        self.content.setCurrentWidget(self.views if graded else self.empty)
        if not graded:
            if exam:
                self.empty.set_text("Chưa có kết quả", "Chấm phiếu xong, số liệu sẽ hiện ở đây.")
            else:
                self.empty.set_text("Chưa có đợt kiểm tra", "Tạo đợt và chấm phiếu trước.")
            self.go_button.setText("Chấm phiếu" if exam else "Mở danh sách đợt")
            return
        results = [a.result for a in self._attempts if a.exam.id == exam.id]
        self._stats = tally_questions(self.exams.variants(exam.id), results)
        self.overview.show_exam(exam, self._attempts, self._stats, self._exams)
        self.questions.set_rows(self._stats if exam.graded_count else [])

    def _show_people(self) -> None:
        unit, keyword = self.unit_box.currentData(), self.search.text()
        self.people.set_rows(
            [
                p
                for p in self._people
                if (unit is None or p.unit == unit) and contains_words(p.full_name, keyword)
            ]
        )

    def _go(self) -> None:
        if self.exam:
            self.open_scan.emit(self.exam_id)
        else:
            self.open_exams.emit()

    # --- Báo cáo ---

    def export(self) -> None:
        exam = self.exam
        name = re.sub(r'[\\/:*?"<>|]+', " ", exam.name).strip(" .")
        start = str(Path(documents()) / f"Bao cao - {name}.xlsx")
        path, _ = QFileDialog.getSaveFileName(self, "Lưu báo cáo", start, EXCEL_FILTER)
        if path:
            self.save_report(Path(path))

    def save_report(self, path: Path) -> None:
        results = [a.result for a in self._attempts if a.exam.id == self.exam_id]
        stats = sorted(self._stats, key=QUESTION_KEYS["rate"])
        try:
            write_report(path, self.exam, results, stats)
        except OSError:
            text = "Tệp có thể đang mở trong Excel. Hãy đóng tệp hoặc chọn tên khác."
            dialogs.inform(self, "error", "Không lưu được báo cáo", text)
            return
        if dialogs.confirm(self, "success", "Đã lưu báo cáo", str(path), "Mở tệp", "Đóng"):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
