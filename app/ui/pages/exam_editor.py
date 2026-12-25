"""Tạo đợt kiểm tra qua 3 bước: thông tin, người tham gia, cấu trúc đề."""

from PySide6.QtCore import QDate, QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QDateEdit,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.exams import (
    DEFAULT_LEVEL_SHARES,
    MAX_MINUTES,
    MAX_NAME_LENGTH,
    MAX_QUESTIONS,
    MAX_VARIANTS,
    MIN_QUESTIONS,
    ExamInput,
    Plan,
    count_stock,
    even_shares,
    make_plan,
    rebalance,
)
from app.core.questions import LEVELS, Question, Topic
from app.core.roster import Soldier, SoldierFilter, filter_soldiers, sort_soldiers
from app.ui import dialogs, icons, theme
from app.ui.forms import set_invalid
from app.ui.levels import LEVEL_COLORS, paint_level_bar
from app.ui.table import (
    EmptyState,
    RowDelegate,
    RowModel,
    RowTable,
    paint_check,
    paint_pill,
    paint_text,
)
from app.ui.widgets import SHADOW_MARGIN, PageHeader, Panel, Stepper, button, label

STEPS = ("Thông tin", "Người tham gia", "Cấu trúc đề")


def _field(grid: QGridLayout, row: int, column: int, text: str, widget: QWidget, span=1) -> None:
    caption = label(text, "label")
    caption.setBuddy(getattr(widget, "box", widget))
    grid.addWidget(caption, row * 2, column, 1, span, Qt.AlignmentFlag.AlignBottom)
    grid.addWidget(widget, row * 2 + 1, column, 1, span)


def _scroll(content: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    area.setWidget(content)
    return area


# --- Bước 1 ---


class InfoStep(QWidget):
    def __init__(self):
        super().__init__()
        form = QWidget()
        form.setMaximumWidth(700)
        grid = QGridLayout(form)
        grid.setContentsMargins(24, 18, 24, 18)
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(6)
        for row in (2, 4, 6):
            grid.setRowMinimumHeight(row, 34)
        self.name = QLineEdit()
        self.name.setMaxLength(MAX_NAME_LENGTH)
        self.name.setPlaceholderText("Ví dụ: Kiểm tra nhận thức chính trị quý I")
        self.unit = QLineEdit()
        self.unit.setMaxLength(MAX_NAME_LENGTH)
        self.unit.setPlaceholderText("In ở đầu đề và phiếu, có thể để trống")
        self.date = QDateEdit()
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("dd/MM/yyyy")
        self.date.setAccessibleName("Ngày kiểm tra")
        self.minutes = Stepper("Thời gian làm bài", 5, MAX_MINUTES, 45, 5, " phút")
        self.minutes.box.setFixedWidth(104)
        self.questions = Stepper("Số câu hỏi", MIN_QUESTIONS, MAX_QUESTIONS, 30, 5, " câu")
        self.variants = Stepper("Số mã đề", 1, MAX_VARIANTS, 4, 1, " mã")
        _field(grid, 0, 0, "Tên đợt kiểm tra *", self.name, 3)
        _field(grid, 1, 0, "Đơn vị tổ chức", self.unit, 2)
        _field(grid, 1, 2, "Ngày kiểm tra", self.date)
        _field(grid, 2, 0, "Số câu hỏi", self.questions)
        _field(grid, 2, 1, "Số mã đề", self.variants)
        _field(grid, 2, 2, "Thời gian làm bài", self.minutes)
        note = QFrame()
        note.setProperty("role", "option")
        row = QHBoxLayout(note)
        row.setContentsMargins(14, 10, 14, 10)
        row.setSpacing(12)
        mark = QLabel()
        mark.setPixmap(icons.pixmap("info", theme.MOSS, 20))
        row.addWidget(mark)
        text = (
            "Các mã đề dùng chung một bộ câu hỏi, khác nhau ở thứ tự câu và thứ tự phương án. "
            "Mã đề được phát xen kẽ để hai người liền nhau không trùng đề."
        )
        row.addWidget(label(text, "muted", wrap=True), 1)
        grid.addWidget(note, 7, 0, 1, 3)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addStretch(1)
        layout.addWidget(form, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(2)
        form.setMinimumWidth(640)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(_scroll(content))

    def reset(self, unit: str) -> None:
        self.name.clear()
        set_invalid(self.name, False)
        self.unit.setText(unit)
        self.date.setDate(QDate.currentDate())
        self.questions.set_value(30)
        self.variants.set_value(4)
        self.minutes.set_value(45)


# --- Bước 2 ---

PEOPLE_COLUMNS = (
    ("STT", None, 56),
    ("Dự", None, 64),
    ("Họ và tên", "full_name", 260),
    ("Cấp bậc", "rank", 150),
    ("Chức vụ", "position", 160),
    ("Đơn vị", "sub_unit", 210),
    ("", None, 16),
)
CHECK, UNIT = 1, 5


class PeopleDelegate(RowDelegate):
    row_height = 44
    toggled = Signal(int)

    def __init__(self):
        super().__init__()
        self.checked: set[int] = set()

    def paint_cell(self, painter: QPainter, option, index, soldier: Soldier) -> None:
        area = option.rect.adjusted(12, 0, -8, 0)
        if index.column() == CHECK:
            paint_check(painter, area, soldier.id in self.checked)
        elif index.column() == UNIT:
            paint_pill(painter, area, index.data(), theme.MOSS, theme.MOSS_SOFT)
        else:
            paint_text(painter, area, index.data())

    def editorEvent(self, event, model, option, index) -> bool:
        if (
            event.type() == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
            and index.column() == CHECK
        ):
            self.toggled.emit(index.row())
            return True
        return False


def _people_cells(row: int, s: Soldier) -> tuple[str, ...]:
    return str(row + 1), "", s.full_name, s.rank, s.position, s.sub_unit_name, ""


class PeopleStep(QWidget):
    changed = Signal()
    open_soldiers = Signal()

    def __init__(self):
        super().__init__()
        self._all: list[Soldier] = []
        self._sort = ("sub_unit", False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(16, 14, 16, 8)
        top.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Tìm họ tên, cấp bậc, chức vụ…")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(
            icons.icon("search", theme.TEXT_MUTED), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search.textChanged.connect(self._apply)
        top.addWidget(self.search, 1)
        top.addWidget(button("Chọn hết danh sách đang hiện", "check", on_click=self.check_shown))
        top.addWidget(button("Bỏ chọn", "x", on_click=self.uncheck_shown))
        layout.addLayout(top)
        # Bấm nhãn đơn vị để chọn hoặc bỏ chọn cả đơn vị.
        holder = QWidget()
        self.units = QHBoxLayout(holder)
        self.units.setContentsMargins(16, 0, 16, 10)
        self.units.setSpacing(8)
        self.unit_area = _scroll(holder)
        self.unit_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.unit_area.setFixedHeight(58)
        layout.addWidget(self.unit_area)
        self.model = RowModel(PEOPLE_COLUMNS, _people_cells)
        self.table = RowTable(self.model, PeopleDelegate(), 2)
        self.delegate: PeopleDelegate = self.table.delegate
        self.delegate.toggled.connect(self.toggle_row)
        self.table.opened.connect(self.toggle_row)
        self.table.sorted.connect(self._sort_by)
        self.table.installEventFilter(self)
        self.empty = EmptyState(
            "soldiers",
            button("Mở danh sách chiến sĩ", "users", "primary", self.open_soldiers.emit),
        )
        self.empty.set_text("Chưa có chiến sĩ", "Hãy nhập danh sách chiến sĩ trước khi tạo đợt.")
        self.stack = QStackedWidget()
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty)
        layout.addWidget(self.stack, 1)
        self._chips: list[tuple[int, QWidget]] = []

    def set_soldiers(self, soldiers: list[Soldier], keep: bool) -> None:
        """Mặc định chọn tất cả. `keep` giữ lựa chọn cũ khi quay lại trang."""
        known = {s.id for s in self._all}
        self._all = soldiers
        ids = {s.id for s in soldiers}
        if keep:
            self.delegate.checked = (self.delegate.checked & ids) | (ids - known)
        else:
            self.delegate.checked = ids
            self._sort = ("sub_unit", False)
            self.search.clear()
            self.table.restore()
        while self.units.count():
            item = self.units.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._chips = []
        names = {s.sub_unit_id: s.sub_unit_name for s in sort_soldiers(soldiers, "sub_unit")}
        for unit_id, name in names.items():
            chip = button(name, kind="chip", tooltip=f"Chọn hoặc bỏ chọn cả {name}")
            chip.setCheckable(True)
            chip.clicked.connect(lambda on, i=unit_id: self._toggle_unit(i, on))
            chip.setProperty("name", name)
            self.units.addWidget(chip)
            self._chips.append((unit_id, chip))
        self.units.addStretch()
        self._apply()

    def chosen(self) -> list[Soldier]:
        """Người dự, xếp theo đơn vị rồi theo tên."""
        return [s for s in sort_soldiers(self._all, "sub_unit") if s.id in self.delegate.checked]

    def _apply(self) -> None:
        criteria = SoldierFilter(keyword=" ".join(self.search.text().split()))
        self.model.set_rows(sort_soldiers(filter_soldiers(self._all, criteria), *self._sort))
        self.stack.setCurrentWidget(self.table if self._all else self.empty)
        self.unit_area.setVisible(bool(self._all))
        index = next(i for i, c in enumerate(PEOPLE_COLUMNS) if c[1] == self._sort[0])
        self.table.show_sort(index, self._sort[1])
        self._refresh()

    def _refresh(self) -> None:
        for unit_id, chip in self._chips:
            members = [s.id for s in self._all if s.sub_unit_id == unit_id]
            count = len(self.delegate.checked.intersection(members))
            chip.setChecked(count == len(members))
            chip.setText(f"{chip.property('name')}  {count}/{len(members)}")
        self.table.viewport().update()
        self.changed.emit()

    def _sort_by(self, column: int) -> None:
        field = PEOPLE_COLUMNS[column][1]
        if field:
            self._sort = (field, field == self._sort[0] and not self._sort[1])
        self._apply()

    def _toggle_unit(self, unit_id: int, on: bool) -> None:
        self._mark((s for s in self._all if s.sub_unit_id == unit_id), on)

    def _mark(self, soldiers, on: bool) -> None:
        ids = {s.id for s in soldiers}
        self.delegate.checked = self.delegate.checked | ids if on else self.delegate.checked - ids
        self._refresh()

    def check_shown(self) -> None:
        self._mark(self.model.rows, True)

    def uncheck_shown(self) -> None:
        self._mark(self.model.rows, False)

    def toggle_row(self, row: int) -> None:
        soldier = self.model.rows[row]
        self._mark([soldier], soldier.id not in self.delegate.checked)

    def eventFilter(self, watched, event) -> bool:
        """Phím cách chọn hoặc bỏ chọn các dòng đang bôi."""
        if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Space:
            rows = self.table.selected()
            if rows:
                self._mark(rows, any(s.id not in self.delegate.checked for s in rows))
            return True
        return False


# --- Bước 3 ---


class _LevelBar(QWidget):
    def __init__(self):
        super().__init__()
        self.counts = dict.fromkeys(LEVELS, 0)
        self.setFixedHeight(10)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_counts(self, counts: dict[int, int]) -> None:
        self.counts = counts
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_level_bar(painter, QRectF(0, 1, self.width(), 8), self.counts)


class _Dot(QWidget):
    def __init__(self, color: str):
        super().__init__()
        self._color = color
        self.setFixedSize(12, 12)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self._color))
        painter.drawEllipse(QPointF(6, 6), 5, 5)


class TopicRow(QWidget):
    """Một chủ đề: ô chọn, tỷ lệ và số câu sẽ rút."""

    toggled = Signal(int, bool)
    changed = Signal()

    def __init__(self, topic: Topic, stock: int):
        super().__init__()
        self.topic = topic
        self.stock = stock
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        self.check = QCheckBox()
        self.check.setAccessibleName(topic.name)
        self.check.clicked.connect(lambda on: self.toggled.emit(topic.id, on))
        row.addWidget(self.check)
        mark = QLabel()
        mark.setPixmap(icons.pixmap(topic.icon, theme.MOSS, 20))
        row.addWidget(mark)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        name = label(topic.name, "label")
        name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        name.setToolTip(topic.name)
        texts.addWidget(name)
        texts.addWidget(label(f"{stock} câu đã duyệt", "muted"))
        row.addLayout(texts, 1)
        self.count = label("", "heading")
        self.count.setMinimumWidth(58)
        self.count.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.count)
        self.share = Stepper(f"Tỷ lệ {topic.name}", 0, 100, 0, 5, "%")
        self.share.box.setFixedWidth(62)
        self.share.changed.connect(self._share_changed)
        row.addWidget(self.share)

    def _share_changed(self, value: int) -> None:
        self.check.setChecked(value > 0)
        self.changed.emit()

    def set_count(self, count: int | None) -> None:
        self.count.setText("" if count is None else f"{count} câu")
        short = count is not None and count > self.stock
        self.count.setProperty("role", "short" if short else "heading")
        self.count.style().unpolish(self.count)
        self.count.style().polish(self.count)


class StructureStep(QWidget):
    changed = Signal()
    open_questions = Signal()

    def __init__(self):
        super().__init__()
        self._updating = False
        self._custom = False  # người dùng đã tự chỉnh tỷ lệ chủ đề
        self.topics: list[Topic] = []
        self.stock = count_stock([])
        self.rows: dict[int, TopicRow] = {}
        self.total = 30
        self.plan = Plan()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 14, 20, 10)
        layout.setSpacing(24)

        left = QVBoxLayout()
        left.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(label("Tỷ lệ chủ đề", "heading"))
        self.topic_total = label("", "chip")
        head.addWidget(self.topic_total, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addStretch()
        head.addWidget(button("Chia đều", kind="chip", on_click=self.split_evenly))
        by_stock = button("Theo ngân hàng", kind="chip", on_click=self.split_by_stock)
        by_stock.setToolTip("Chia tỷ lệ theo số câu đã duyệt của từng chủ đề và mức độ")
        head.addWidget(by_stock)
        left.addLayout(head)
        self.topic_area = QScrollArea()
        self.topic_area.setWidgetResizable(True)
        self.topic_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.topic_area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        left.addWidget(self.topic_area, 1)
        layout.addLayout(left, 3)

        line = QFrame()
        line.setFixedWidth(1)
        line.setProperty("role", "divider")
        layout.addWidget(line)

        side = QWidget()
        right = QVBoxLayout(side)
        right.setContentsMargins(0, 0, 8, 0)
        right.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(label("Tỷ lệ mức độ", "heading"))
        self.level_total = label("", "chip")
        head.addWidget(self.level_total)
        head.addStretch()
        right.addLayout(head)
        self.levels: dict[int, Stepper] = {}
        self.level_counts: dict[int, QLabel] = {}
        for level, name in LEVELS.items():
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(_Dot(LEVEL_COLORS[level][2]))
            row.addWidget(label(name))
            row.addStretch()
            count = label("", "label")
            row.addWidget(count)
            stepper = Stepper(f"Tỷ lệ {name}", 0, 100, DEFAULT_LEVEL_SHARES[level], 5, "%")
            stepper.changed.connect(self._refresh)
            row.addWidget(stepper)
            right.addLayout(row)
            self.levels[level] = stepper
            self.level_counts[level] = count
        self.bar = _LevelBar()
        right.addWidget(self.bar)
        right.addSpacing(4)
        self.result = QFrame()
        box = QVBoxLayout(self.result)
        box.setContentsMargins(14, 10, 14, 12)
        box.setSpacing(6)
        title = QHBoxLayout()
        self.result_icon = QLabel()
        self.result_title = label("", "label", wrap=True)
        title.addWidget(self.result_icon, 0, Qt.AlignmentFlag.AlignTop)
        title.addWidget(self.result_title, 1)
        box.addLayout(title)
        self.result_text = label("", wrap=True)
        box.addWidget(self.result_text)
        self.bank_button = button(
            "Mở ngân hàng câu hỏi", "library-big", on_click=self.open_questions.emit
        )
        box.addWidget(self.bank_button, 0, Qt.AlignmentFlag.AlignLeft)
        right.addWidget(self.result)
        right.addStretch()
        area = _scroll(side)
        area.setMinimumWidth(350)
        layout.addWidget(area, 2)

    def set_bank(self, topics: list[Topic], questions: list[Question], keep: bool) -> None:
        old = {i: row.share.value() for i, row in self.rows.items()} if keep else {}
        self._custom = self._custom and keep
        self.topics = topics
        self.stock = count_stock(questions)
        self.rows = {}
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 10, 0)
        column.setSpacing(8)
        for topic in topics:
            stock = sum(self.stock[topic.id, level] for level in LEVELS)
            row = TopicRow(topic, stock)
            row.toggled.connect(self._toggle_topic)
            row.changed.connect(self._share_edited)
            column.addWidget(row)
            self.rows[topic.id] = row
        column.addStretch()
        self.topic_area.setWidget(content)
        if self._custom:
            self._set_shares({i: old.get(i, 0) for i in self.rows})
        else:
            available = [i for i, row in self.rows.items() if row.stock] or list(self.rows)
            self._set_shares(even_shares(available))
        if not keep:
            self._set_levels(DEFAULT_LEVEL_SHARES)

    def set_total(self, total: int) -> None:
        self.total = total
        self._refresh()

    def topic_shares(self) -> dict[int, int]:
        return {i: row.share.value() for i, row in self.rows.items() if row.share.value()}

    def level_shares(self) -> dict[int, int]:
        return {level: stepper.value() for level, stepper in self.levels.items()}

    def _set_shares(self, shares: dict[int, int]) -> None:
        self._updating = True
        for topic_id, row in self.rows.items():
            row.share.set_value(shares.get(topic_id, 0))
            row.check.setChecked(shares.get(topic_id, 0) > 0)
        self._updating = False
        self._refresh()

    def _set_levels(self, shares: dict[int, int]) -> None:
        self._updating = True
        for level, stepper in self.levels.items():
            stepper.set_value(shares.get(level, 0))
        self._updating = False
        self._refresh()

    def _share_edited(self) -> None:
        if not self._updating:
            self._custom = True
            self._refresh()

    def _toggle_topic(self, topic_id: int, on: bool) -> None:
        """Bỏ một chủ đề thì phần của nó chia lại cho các chủ đề khác, và ngược lại."""
        self._custom = True
        shares = self.topic_shares()
        shares.pop(topic_id, None)
        if on:
            part = 100 // (len(shares) + 1)
            others = split_rest(shares, 100 - part)
            self._set_shares({**others, topic_id: part})
        else:
            self._set_shares(rebalance(shares) if shares else {})

    def split_evenly(self) -> None:
        self._set_shares(even_shares(list(self.topic_shares()) or list(self.rows)))

    def split_by_stock(self) -> None:
        if not sum(self.stock.values()):
            return
        chosen = [i for i in self.topic_shares() if self.rows[i].stock] or [
            i for i, row in self.rows.items() if row.stock
        ]
        self._set_shares(rebalance({i: self.rows[i].stock for i in chosen}))
        levels = {v: sum(self.stock[i, v] for i in chosen) for v in LEVELS}
        self._set_levels(rebalance(levels))

    def _refresh(self) -> None:
        if self._updating:
            return
        topic_shares, level_shares = self.topic_shares(), self.level_shares()
        names = {topic.id: topic.name for topic in self.topics}
        self.plan = make_plan(self.total, topic_shares, level_shares, self.stock, names)
        for total, chip in (
            (sum(topic_shares.values()), self.topic_total),
            (sum(level_shares.values()), self.level_total),
        ):
            chip.setText(f"Tổng {total}%")
            chip.setProperty("role", "chip" if total == 100 else "chip-error")
            chip.style().unpolish(chip)
            chip.style().polish(chip)
        for topic_id, row in self.rows.items():
            row.set_count(self.plan.topics.get(topic_id))
        for level, text in self.level_counts.items():
            count = self.plan.levels.get(level)
            text.setText("" if count is None else f"{count} câu")
        self.bar.set_counts({level: self.plan.levels.get(level, 0) for level in LEVELS})
        self._show_result()
        self.changed.emit()

    def _show_result(self) -> None:
        problems = self.plan.problems
        empty = not sum(self.stock.values())
        if empty:
            title = "Chưa có câu hỏi nào được duyệt"
            text = "Đề chỉ lấy câu đã duyệt. Hãy mở ngân hàng, kiểm tra và duyệt câu hỏi trước."
        elif problems:
            title = "Chưa tạo được đề"
            text = ".\n".join(problems[:3]) + "."
            if len(problems) > 3:
                text += f"\nCòn {len(problems) - 3} chỗ khác."
        else:
            title = f"Đủ {self.total} câu theo cả hai tỷ lệ"
            text = "Câu hỏi được rút ngẫu nhiên từ các câu đã duyệt."
        bad = bool(problems) or empty
        self.result.setProperty("role", "problem" if bad else "option")
        self.result.style().unpolish(self.result)
        self.result.style().polish(self.result)
        name, color = ("triangle-alert", theme.WARNING) if bad else ("circle-check", theme.MOSS)
        self.result_icon.setPixmap(icons.pixmap(name, color, 20))
        self.result_title.setText(title)
        self.result_text.setText(text)
        self.bank_button.setVisible(empty)


def split_rest(shares: dict[int, int], total: int) -> dict[int, int]:
    """Thu nhỏ các tỷ lệ hiện có để cộng lại bằng `total`."""
    if not shares:
        return {}
    scaled = {key: share * total // 100 for key, share in rebalance(shares).items()}
    for key in sorted(scaled, key=lambda k: -shares[k])[: total - sum(scaled.values())]:
        scaled[key] += 1
    return scaled


# --- Trang ---


class ExamEditorPage(QWidget):
    back = Signal()
    created = Signal(int)
    open_questions = Signal()
    open_soldiers = Signal()

    def __init__(self, database, exams, questions, roster):
        super().__init__()
        self.db = database
        self.exams = exams
        self.questions = questions
        self.roster = roster
        self._bank: list[Question] = []
        self._draft = False  # đang tạo dở, quay lại thì giữ nguyên
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 0, 4, 0)
        outer.setSpacing(0)
        self.step_buttons = []
        for index, name in enumerate(STEPS):
            step = button(f"{index + 1}. {name}", kind="step", on_click=lambda i=index: self.go(i))
            step.setCheckable(True)
            self.step_buttons.append(step)
        header = PageHeader(
            "Tạo đợt kiểm tra",
            "Điền thông tin, chọn người, chia tỷ lệ",
            *self.step_buttons,
            back_text="Các đợt",
        )
        header.back.connect(self.leave)
        outer.addWidget(header)
        panel = Panel(padding=0)
        panel.body.setSpacing(0)
        panel.body.setContentsMargins(*[SHADOW_MARGIN + 1] * 4)
        outer.addWidget(panel, 1)
        self.info = InfoStep()
        self.people = PeopleStep()
        self.structure = StructureStep()
        self.stack = QStackedWidget()
        for step in (self.info, self.people, self.structure):
            self.stack.addWidget(step)
        panel.body.addWidget(self.stack, 1)
        foot_widget = QWidget()
        foot_widget.setFixedHeight(62)
        foot = QHBoxLayout(foot_widget)
        foot.setContentsMargins(20, 8, 16, 10)
        foot.setSpacing(10)
        self.status = label("", "muted")
        foot.addWidget(self.status, 1)
        self.previous = button("Quay lại", "arrow-left", on_click=lambda: self.go(self.step - 1))
        self.next = button("Tiếp tục", "arrow-right", "primary", self._next)
        self.create_button = button("Tạo đề", "check", "primary", self.create)
        for item in (self.previous, self.next, self.create_button):
            foot.addWidget(item)
        panel.body.addWidget(foot_widget)

        self.info.name.textChanged.connect(self._name_changed)
        self.info.name.returnPressed.connect(self._next)
        for stepper in (self.info.questions, self.info.variants):
            stepper.changed.connect(self._refresh)
        self.people.changed.connect(self._refresh)
        self.structure.changed.connect(self._refresh)
        self.people.open_soldiers.connect(self.open_soldiers)
        self.structure.open_questions.connect(self.open_questions)
        self.go(0)

    @property
    def step(self) -> int:
        return self.stack.currentIndex()

    def discard(self) -> None:
        """Bỏ đợt đang tạo dở vì dữ liệu vừa được thay bằng bản sao lưu."""
        self._draft = False

    def on_show(self) -> None:
        keep = self._draft
        if not keep:
            self.info.reset(self.db.get_setting("exam_unit"))
        self._bank = self.questions.questions()
        self.people.set_soldiers(self.roster.soldiers(), keep)
        self.structure.set_bank(self.questions.topics(), self._bank, keep)
        self._draft = True
        if not keep:
            self.go(0)
            self._start = self._choices()
        self._refresh()

    def _choices(self) -> tuple:
        return self.exam_input(), {s.id for s in self.people.chosen()}

    def may_leave(self) -> bool:
        """Hỏi trước khi bỏ đợt đang tạo dở. Chưa đổi gì thì không hỏi."""
        if self._draft and (self.step or self._choices() != self._start):
            text = "Các lựa chọn của đợt này chưa được lưu."
            if not dialogs.confirm(
                self, "leave", "Bỏ đợt đang tạo?", text, "Bỏ đợt này", "Tạo tiếp"
            ):
                return False
        self._draft = False
        return True

    def leave(self) -> None:
        if self.may_leave():
            self.back.emit()

    def go(self, step: int) -> None:
        if step > 0 and not self._has_name():
            step = 0
        self.structure.set_total(self.info.questions.value())
        self.stack.setCurrentIndex(step)
        if step == 0:
            self.info.name.setFocus()
        self._refresh()

    def _has_name(self) -> bool:
        ok = bool(self.info.name.text().strip())
        if not ok:
            set_invalid(self.info.name, True)
            self.info.name.setFocus()
            dialogs.toast(self, "Hãy đặt tên cho đợt kiểm tra", "warning")
        return ok

    def _name_changed(self) -> None:
        set_invalid(self.info.name, False)
        self._refresh()

    def _next(self) -> None:
        self.go(self.step + 1)

    def _refresh(self) -> None:
        step, people = self.step, len(self.people.delegate.checked)
        for index, item in enumerate(self.step_buttons):
            item.setChecked(index == step)
        self.previous.setVisible(step > 0)
        self.next.setVisible(step < len(STEPS) - 1)
        self.create_button.setVisible(step == len(STEPS) - 1)
        self.create_button.setEnabled(bool(people) and not self.structure.plan.problems)
        questions, variants = self.info.questions.value(), self.info.variants.value()
        self.status.setText(f"{people} người dự, {questions} câu hỏi, {variants} mã đề")

    def exam_input(self) -> ExamInput:
        return ExamInput(
            name=self.info.name.text(),
            unit=self.info.unit.text(),
            exam_date=self.info.date.date().toPython(),
            minutes=self.info.minutes.value(),
            question_count=self.info.questions.value(),
            variant_count=self.info.variants.value(),
            topic_shares=self.structure.topic_shares(),
            level_shares=self.structure.level_shares(),
        )

    def create(self) -> None:
        item = self.exam_input()
        try:
            exam_id = self.exams.create(item, self._bank, self.people.chosen())
        except ValueError as error:
            dialogs.inform(self, "error", "Chưa tạo được đợt kiểm tra", f"{error}.")
            return
        self.db.set_setting("exam_unit", " ".join(item.unit.split()))
        self._draft = False
        self.created.emit(exam_id)
