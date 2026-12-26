"""Thống kê từng đợt và chung các đợt: biểu đồ, xếp hạng, câu hay sai, báo cáo Excel."""

import re
from collections import defaultdict
from fractions import Fraction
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
from app.core.grading import GRADES, Thresholds, format_score
from app.core.questions import LEVELS
from app.core.statistics import (
    Attempt,
    Person,
    QuestionStat,
    Ranked,
    Summary,
    correct_rates,
    format_percent,
    group_people,
    rank_exam,
    rank_people,
    summarize,
    summarize_people,
    summarize_people_units,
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
ONE_EXAM, ALL_EXAMS = range(2)
SECTIONS = (("Từng đợt", "clipboard-list"), ("Chung các đợt", "layers"))
OVERVIEW, RANKING, QUESTIONS, OVERALL, OVERALL_RANKING, PEOPLE = range(6)
VIEWS = (  # (mục, tên, icon)
    (ONE_EXAM, "Tổng quan", "chart-column"),
    (ONE_EXAM, "Bảng xếp hạng", "trophy"),
    (ONE_EXAM, "Câu hay sai", "target"),
    (ALL_EXAMS, "Tổng quan chung", "chart-column"),
    (ALL_EXAMS, "Bảng xếp hạng chung", "trophy"),
    (ALL_EXAMS, "Từng người", "history"),
)
PEOPLE_VIEWS = (RANKING, OVERALL_RANKING, PEOPLE)  # có ô tìm tên và lọc đơn vị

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

RANKING_COLUMNS = (
    ("Hạng", "place", 84),
    ("Họ và tên", "name", 240),
    ("Đơn vị", "unit", 150),
    ("Mã đề", "code", 100),
    ("Đúng", "correct", 100),
    ("Điểm", "score", 100),
    ("Xếp loại", "grade", 150),
    ("Thao tác", None, 90),
)
RANKING_KEYS = {
    "place": lambda r: r.place,
    "name": lambda r: name_key(r.item.result.full_name),
    "unit": lambda r: (text_key(r.item.result.unit), r.place),
    "code": lambda r: (r.item.result.code, r.place),
    "correct": lambda r: r.item.result.correct,
    "score": lambda r: r.item.result.score,
    "grade": lambda r: r.place,
}
OVERALL_COLUMNS = (
    ("Hạng", "place", 84),
    ("Họ và tên", "name", 240),
    ("Đơn vị", "unit", 120),
    ("Đã thi", "done", 92),
    ("Điểm TB", "average", 94),
    ("Cao nhất", "highest", 98),
    ("Thấp nhất", "lowest", 104),
    ("Nhận thức", "grade", 140),
    ("Thao tác", None, 90),
)
OVERALL_KEYS = {
    "place": lambda r: r.place,
    "name": lambda r: name_key(r.item.full_name),
    "unit": lambda r: (text_key(r.item.unit), r.place),
    "done": lambda r: len(r.item.done),
    "average": lambda r: r.item.average,
    "highest": lambda r: max(_scores(r.item)),
    "lowest": lambda r: min(_scores(r.item)),
    "grade": lambda r: r.place,
}


def _scores(person: Person) -> list[Fraction]:
    return [a.result.score for a in person.done]


def _ranking_cells(_row: int, ranked: Ranked[Attempt]) -> tuple[str, ...]:
    result = ranked.item.result
    return (
        str(ranked.place),
        result.full_name,
        result.unit,
        result.code,
        f"{result.correct}/{result.question_count}",
        format_score(result.score),
        GRADES[ranked.item.grade],
        "",
    )


def _overall_cells(_row: int, ranked: Ranked[Person], grade: str) -> tuple[str, ...]:
    person, scores = ranked.item, _scores(ranked.item)
    return (
        str(ranked.place),
        person.full_name,
        person.unit,
        f"{len(scores)}/{len(person.attempts)} đợt",
        format_score(person.average),
        format_score(max(scores)),
        format_score(min(scores)),
        GRADES[grade],
        "",
    )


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
            painter.setFont(_semibold(option.font))
        paint_text(painter, area, index.data())


class RankingDelegate(RowDelegate):
    """Ba hạng đầu có huy chương kèm số hạng."""

    actions = (("view", "history", "Xem lịch sử các đợt"),)
    row_height = 48

    def __init__(self, columns: tuple, grade_of):
        super().__init__()
        self._fields = [column[1] for column in columns]
        self._grade_of = grade_of

    def paint_number(self, painter: QPainter, option, index, ranked: Ranked) -> None:
        rect = option.rect
        if ranked.place > len(theme.MEDALS):
            super().paint_number(painter, option, index, ranked)
            return
        color, background = theme.MEDALS[ranked.place - 1]
        pill = QRectF(rect.center().x() - 27, rect.center().y() - 14, 54, 28)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(background))
        painter.drawRoundedRect(pill, 14, 14)
        box = QRectF(pill.left() + 8, pill.center().y() - 8.5, 17, 17)
        icons.paint_icon(painter, "medal", box, color)
        painter.setPen(QColor(theme.TEXT))
        painter.setFont(_semibold(option.font))
        paint_text(painter, pill.toRect().adjusted(30, 0, 0, 0), index.data())

    def paint_cell(self, painter: QPainter, option, index, ranked: Ranked) -> None:
        area = option.rect.adjusted(12, 0, -8, 0)
        field = self._fields[index.column()]
        if field == "grade":
            icon, color, background = GRADE_STYLES[self._grade_of(ranked.item)]
            paint_pill(painter, area, index.data(), color, background, icon)
            return
        if field in ("score", "average") or (field == "name" and ranked.place <= 3):
            painter.setFont(_semibold(option.font))
        paint_text(painter, area, index.data())


def _semibold(font: QFont) -> QFont:
    font = QFont(font)
    font.setWeight(QFont.Weight.DemiBold)
    return font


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
    """Các biểu đồ của một đợt, hoặc chung các đợt. Màn hình hẹp thì xếp một cột."""

    exam_chosen = Signal(int)

    def __init__(self, overall: bool = False):
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(4, 0, 4, 0)
        column.setSpacing(0)

        result = self._panel("Mức độ nhận thức chung" if overall else "Kết quả đợt")
        numbers = QGridLayout()
        numbers.setHorizontalSpacing(18)
        numbers.setVerticalSpacing(0)
        self.numbers = {"rate": label("", "figure")}
        self.numbers["rate"].setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        numbers.addWidget(self.numbers["rate"], 0, 0)
        numbers.addWidget(label("Tỷ lệ đạt", "muted"), 1, 0)
        for key, name in (
            ("done", "Người đã thi" if overall else "Đã chấm"),
            ("average", "Điểm trung bình"),
            ("last", "Đợt đã chấm" if overall else "Chưa nộp"),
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
        summaries = _exam_summaries(exams, attempts)
        results = [a.result for a in attempts if a.exam.id == exam.id]
        total = summarize(results, exam.thresholds)
        notes = [_marks_text(exam.thresholds)]
        if total.review:
            notes.append(f"Còn {total.review} phiếu chờ duyệt, chưa tính vào thống kê.")
        self._show_result(total, str(total.absent), " ".join(notes))
        self.units.set_units(summarize_units(results, exam.thresholds))
        graded = [(e, s) for e, s in summaries if s.done or e.id == exam.id]
        place = next(i for i, (e, _) in enumerate(graded) if e.id == exam.id)
        end = max(place + 1, len(graded)) if place >= len(graded) - TREND_LIMIT else place + 1
        self._show_trend(graded[max(0, end - TREND_LIMIT) : end], exam.id)
        self._show_answers(stats)

    def show_overall(
        self,
        people: list[Person],
        marks: Thresholds,
        attempts: list[Attempt],
        stats: list[QuestionStat],
        exams: list[Exam],
    ) -> None:
        graded = [(e, s) for e, s in _exam_summaries(exams, attempts) if s.done]
        note = f"Mỗi người tính theo điểm trung bình các đợt đã thi. {_marks_text(marks)}"
        self._show_result(summarize_people(people, marks), str(len(graded)), note)
        self.units.set_units(summarize_people_units(people, marks))
        self._show_trend(graded[-TREND_LIMIT:], None)
        self._show_answers(stats)

    def _show_result(self, total: Summary, last: str, note: str) -> None:
        self.numbers["rate"].setText(format_percent(total.pass_rate))
        self.numbers["done"].setText(f"{total.done}/{total.participants}")
        average = "–" if total.average is None else format_score(total.average)
        self.numbers["average"].setText(average)
        self.numbers["last"].setText(last)
        self.note.setText(note)
        self.bar.set_grades(total.grades)
        self.legend.set_grades(total.grades)

    def _show_trend(self, exams: list[tuple[Exam, Summary]], current: int | None) -> None:
        self.trend.set_points(
            [
                TrendPoint(e.id, f"{e.exam_date:%d/%m/%y}", f"{e.name}, {e.exam_date:%d/%m/%Y}", s)
                for e, s in exams
            ],
            current,
        )

    def _show_answers(self, stats: list[QuestionStat]) -> None:
        topics = correct_rates(stats, lambda q: q.topic)
        order = sorted(topics, key=lambda name: (-topics[name][0] / (topics[name][1] or 1), name))
        self.topics.set_rows([RateRow(name, *topics[name]) for name in order])
        levels = correct_rates(stats, lambda q: q.level)
        self.levels.set_rows(
            [RateRow(name, *levels[level]) for level, name in LEVELS.items() if level in levels]
        )


def _marks_text(marks: Thresholds) -> str:
    return (
        f"Giỏi từ {format_score(marks.excellent)}, khá từ {format_score(marks.good)}, "
        f"đạt từ {format_score(marks.passed)} điểm."
    )


def _exam_summaries(exams: list[Exam], attempts: list[Attempt]) -> list[tuple[Exam, Summary]]:
    """Kết quả từng đợt, từ cũ đến mới."""
    groups = {exam.id: [] for exam in exams}
    for attempt in attempts:
        groups[attempt.exam.id].append(attempt.result)
    return [(e, summarize(groups[e.id], e.thresholds)) for e in reversed(exams)]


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
        self._marks = Thresholds()
        self._overall_ready = False  # số liệu chung chỉ tính khi mở mục đó
        self._updating = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 0, 4, 0)
        outer.setSpacing(0)
        self.export_button = button("Xuất Excel", "file-down", "primary", self.export)
        self.sections = QButtonGroup(self)
        for index, (name, icon) in enumerate(SECTIONS):
            choice = button(name, icon, "step")
            choice.setCheckable(True)
            self.sections.addButton(choice, index)
        self.sections.idClicked.connect(self.show_section)
        header = PageHeader(
            "Thống kê",
            "Kết quả từng đợt và chung các đợt",
            *self.sections.buttons(),
            self.export_button,
        )
        header.back.connect(self.back)
        outer.addWidget(header)

        self.tools = QWidget()
        tools = QHBoxLayout(self.tools)
        tools.setContentsMargins(24, 10, 24, 0)
        tools.setSpacing(8)
        self.tabs = QButtonGroup(self)
        for index, (_, name, icon) in enumerate(VIEWS):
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
        self.exam_box.setMinimumWidth(230)
        self.exam_box.currentIndexChanged.connect(self._exam_changed)
        tools.addWidget(self.exam_box)
        self.unit_box = QComboBox()
        self.unit_box.setAccessibleName("Lọc theo đơn vị")
        self.unit_box.setMinimumWidth(150)
        self.unit_box.currentIndexChanged.connect(self._show_lists)
        tools.addWidget(self.unit_box)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Tìm họ tên…")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(180)
        self.search.addAction(
            icons.icon("search", theme.TEXT_MUTED), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search.textChanged.connect(self._show_lists)
        tools.addWidget(self.search)
        outer.addWidget(self.tools)

        self.overview = Overview()
        self.overview.exam_chosen.connect(self.select_exam)
        self.overall = Overview(overall=True)
        self.overall.exam_chosen.connect(self._open_exam)
        self.ranking = RowsView(
            RANKING_COLUMNS,
            _ranking_cells,
            RankingDelegate(RANKING_COLUMNS, lambda attempt: attempt.grade),
            RANKING_KEYS,
            ("place", False),
        )
        self.ranking.opened.connect(lambda ranked: self._open_person(ranked.item.soldier_id))
        self.overall_ranking = RowsView(
            OVERALL_COLUMNS,
            lambda row, r: _overall_cells(row, r, self._marks.grade(r.item.average)),
            RankingDelegate(OVERALL_COLUMNS, lambda person: self._marks.grade(person.average)),
            OVERALL_KEYS,
            ("place", False),
        )
        self.overall_ranking.opened.connect(lambda ranked: self._open_person(ranked.id))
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
        self.people.opened.connect(lambda person: self._open_person(person.id))
        self.views = QStackedWidget()  # cùng thứ tự với VIEWS
        for view in (
            self.overview,
            self.ranking,
            self.questions,
            self.overall,
            self.overall_ranking,
            self.people,
        ):
            if isinstance(view, Overview):
                self.views.addWidget(view)
                continue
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

    def reset(self, exam_id: int | None = None) -> None:
        """Về mặc định: tổng quan của đợt đã chấm gần nhất hoặc đợt được chỉ định."""
        self.exam_id = exam_id
        self.unit_box.setCurrentIndex(0)
        self.search.clear()
        for view in (self.ranking, self.questions, self.overall_ranking, self.people):
            view.reset()
        self.show_view(OVERVIEW)
        for view in (self.overview, self.overall):
            view.verticalScrollBar().setValue(0)

    def on_show(self) -> None:
        self._exams = self.exams.exams()
        self._attempts = self.repo.attempts(self._exams)
        self._people = group_people(self._attempts)
        self._marks = self.exams.thresholds()
        self._overall_ready = False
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
        self._show_exam()
        self._show_lists()
        self.show_view(self.tabs.checkedId())

    def show_section(self, section: int) -> None:
        """Mở trang đầu của một mục."""
        self.show_view(OVERVIEW if section == ONE_EXAM else OVERALL)

    def show_view(self, index: int) -> None:
        section = VIEWS[index][0]
        self.sections.button(section).setChecked(True)
        self.tabs.button(index).setChecked(True)
        for tab, (owner, *_) in enumerate(VIEWS):
            self.tabs.button(tab).setVisible(owner == section)
        self.views.setCurrentIndex(index)
        self.exam_box.setVisible(section == ONE_EXAM)
        self.export_button.setVisible(section == ONE_EXAM)
        self.unit_box.setVisible(index in PEOPLE_VIEWS)
        self.search.setVisible(index in PEOPLE_VIEWS)
        if index == OVERALL:
            self._show_overall()

    def _show_overall(self) -> None:
        if self._overall_ready or not self._attempts:
            return
        self._overall_ready = True
        results = defaultdict(list)
        for attempt in self._attempts:
            results[attempt.exam.id].append(attempt.result)
        stats = []
        for exam in self._exams:
            if exam.graded_count:
                stats += tally_questions(self.exams.variants(exam.id), results[exam.id])
        self.overall.show_overall(self._people, self._marks, self._attempts, stats, self._exams)

    def _open_exam(self, exam_id: int) -> None:
        self.select_exam(exam_id)
        self.show_view(OVERVIEW)

    def _open_person(self, soldier_id: int | None) -> None:
        person = next((p for p in self._people if p.id == soldier_id), None)
        if person:
            PersonDialog(self, person).exec()
        else:
            dialogs.toast(self, "Hồ sơ người này đã bị xóa khỏi danh sách", "info")

    def _exam_changed(self) -> None:
        if not self._updating:
            self.exam_id = self.exam_box.currentData()
            self._show_exam()
            self._show_lists()

    def select_exam(self, exam_id: int) -> None:
        self.exam_box.setCurrentIndex(self.exam_box.findData(exam_id))

    def _show_exam(self) -> None:
        exam = self.exam
        graded = any(e.graded_count for e in self._exams)
        self.tools.setVisible(graded)
        for choice in self.sections.buttons():
            choice.setVisible(graded)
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

    def _show_lists(self) -> None:
        """Lọc các bảng theo người. Hạng vẫn là hạng trong cả đợt hoặc cả đơn vị."""
        unit, keyword = self.unit_box.currentData(), self.search.text()

        def wanted(who) -> bool:
            return (unit is None or who.unit == unit) and contains_words(who.full_name, keyword)

        ranking = rank_exam(a for a in self._attempts if a.exam.id == self.exam_id)
        self.ranking.set_rows([r for r in ranking if wanted(r.item.result)])
        overall = rank_people(self._people)
        self.overall_ranking.set_rows([r for r in overall if wanted(r.item)])
        self.people.set_rows([p for p in self._people if wanted(p)])
        for view, count in ((self.ranking, len(ranking)), (self.overall_ranking, len(overall))):
            if count:
                view.empty.set_text("Không có ai phù hợp", "Thử từ khóa khác hoặc bỏ bộ lọc.")
            else:
                view.empty.set_text("Chưa có bảng xếp hạng", "Chấm phiếu xong, hạng sẽ hiện ở đây.")
        self.people.empty.set_text("Không có ai phù hợp", "Thử từ khóa khác hoặc bỏ bộ lọc.")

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
