"""Ngân hàng câu hỏi: tổng quan theo chủ đề, tìm, lọc, xem, soạn, duyệt, nhập Excel."""

from PySide6.QtCore import QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from app.core.questions import (
    APPROVED,
    LEVELS,
    STATUSES,
    Question,
    QuestionFilter,
    Topic,
    filter_questions,
    level_counts,
    sort_questions,
)
from app.importers.question_excel import sample_questions
from app.ui import dialogs, icons, sound, theme
from app.ui.forms import fill_filter
from app.ui.pages.question_dialogs import (
    QuestionDialog,
    QuestionImportDialog,
    QuestionViewDialog,
    TopicsDialog,
)
from app.ui.table import (
    EmptyState,
    RowDelegate,
    RowModel,
    RowTable,
    paint_pill,
    paint_text,
    paint_two_lines,
)
from app.ui.widgets import SHADOW_MARGIN, PageHeader, Panel, button, label

# (tiêu đề, khóa sắp xếp, độ rộng)
COLUMNS = (
    ("STT", None, 56),
    ("Câu hỏi", "content", 300),
    ("Chủ đề", "topic", 210),
    ("Mức độ", "level", 124),
    ("Đáp án", "answer", 86),
    ("Trạng thái", "status", 128),
    ("Thao tác", None, 142),
)
CONTENT, TOPIC, LEVEL, ANSWER, STATUS, ACTIONS = range(1, 7)
# mức độ: (màu chữ, màu nền nhãn, màu trên thanh tổng quan)
LEVEL_COLORS = {
    1: (theme.MOSS, theme.MOSS_SOFT, theme.MOSS),
    2: (theme.ACCENT_DARK, theme.ACCENT_SOFT, theme.ACCENT),
    3: (theme.SURFACE, theme.ACCENT_DARK, theme.ACCENT_DARK),
}
TILES_PER_ROW = 4


class QuestionDelegate(RowDelegate):
    actions = (("view", "eye", "Xem"), ("edit", "pencil", "Sửa"), ("delete", "trash-2", "Xóa"))
    row_height = 56

    def paint_cell(self, painter: QPainter, option, index, question: Question) -> None:
        area = option.rect.adjusted(12, 0, -8, 0)
        if index.column() in (CONTENT, TOPIC):
            if index.column() == TOPIC:
                painter.setPen(QColor(theme.TEXT_MUTED))
            paint_two_lines(painter, area, index.data())
        elif index.column() == LEVEL:
            color, background, _ = LEVEL_COLORS[question.level]
            if background == theme.ACCENT_SOFT and option.state & QStyle.StateFlag.State_Selected:
                background = theme.SURFACE  # nền nhãn trùng màu dòng đang chọn
            paint_pill(painter, area, index.data(), color, background)
        elif index.column() == ANSWER:
            circle = QRect(area.left() + 8, area.center().y() - 14, 28, 28)
            painter.setBrush(QColor(theme.MOSS_SOFT))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(circle)
            font = QFont(option.font)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
            painter.setPen(QColor(theme.MOSS))
            painter.drawText(circle, Qt.AlignmentFlag.AlignCenter, question.answer)
        elif index.column() == STATUS:
            name, color = (
                ("circle-check", theme.MOSS)
                if question.approved
                else (
                    "clock",
                    theme.WARNING,
                )
            )
            icons.paint_icon(
                painter, name, QRectF(area.left(), area.center().y() - 8, 17, 17), color
            )
            painter.setPen(QColor(color))
            paint_text(painter, area.adjusted(24, 0, 0, 0), index.data())


def _cells(row: int, question: Question) -> tuple[str, ...]:
    return (
        str(row + 1),
        question.content,
        question.topic,
        LEVELS[question.level],
        question.answer,
        STATUSES[question.status],
        "",
    )


def _paint_level_bar(painter: QPainter, area: QRectF, counts: dict[int, int]) -> None:
    """Thanh tỷ lệ các mức độ, các đoạn cách nhau 2 px."""
    total = sum(counts.values())
    painter.setPen(Qt.PenStyle.NoPen)
    radius = area.height() / 2
    if not total:
        painter.setBrush(QColor(theme.BORDER))
        painter.drawRoundedRect(area, radius, radius)
        return
    shown = [level for level, count in counts.items() if count]
    usable = area.width() - 2 * (len(shown) - 1)
    left = area.left()
    for level in shown:
        width = usable * counts[level] / total
        painter.setBrush(QColor(LEVEL_COLORS[level][2]))
        painter.drawRoundedRect(QRectF(left, area.top(), width, area.height()), radius, radius)
        left += width + 2


class _Tile(QAbstractButton):
    """Ô tổng quan bấm để lọc. Ô đang chọn có viền cam đậm và nền cam nhạt."""

    def __init__(self, name: str):
        super().__init__()
        self.counts = level_counts([])
        self.setCheckable(True)
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.clicked.connect(lambda: sound.play("click"))

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    def _paint_frame(self, painter: QPainter) -> QRectF:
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
    def _bold(size: int = 14) -> QFont:
        font = QFont(theme.FONT_FAMILY)
        font.setPixelSize(size)
        font.setWeight(QFont.Weight.DemiBold)
        return font


class TopicTile(_Tile):
    def __init__(self, topic: Topic):
        super().__init__(topic.name)
        self.topic = topic
        self.setToolTip(topic.name)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        rect = self._paint_frame(painter)
        left = int(rect.left()) + 12
        if rect.width() >= 220:  # ô hẹp bỏ biểu tượng để đủ chỗ cho tên chủ đề
            circle = QRectF(rect.left() + 10, rect.center().y() - 16, 32, 32)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.MOSS_SOFT))
            painter.drawEllipse(circle)
            icons.paint_icon(painter, self.topic.icon, circle.adjusted(7, 7, -7, -7), theme.MOSS)
            left = int(circle.right()) + 10
        painter.setFont(self._bold(16))
        painter.setPen(QColor(theme.TEXT))
        count = str(self.total)
        width = painter.fontMetrics().horizontalAdvance(count)
        right = int(rect.right()) - 12
        area = QRect(left, int(rect.top()), 0, int(rect.height()) - 8)
        area.setRight(right)
        painter.drawText(area, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, count)
        painter.setFont(self.font())
        paint_two_lines(painter, area.adjusted(0, 0, -width - 8, 0), self.topic.name)
        bar = QRectF(area.left(), rect.bottom() - 9, right - area.left(), 4)
        _paint_level_bar(painter, bar, self.counts)


class SummaryTile(_Tile):
    """Ô toàn bộ ngân hàng: tổng số câu, số câu đã duyệt và tỷ lệ mức độ."""

    def __init__(self):
        super().__init__("Toàn bộ ngân hàng câu hỏi")
        self.approved = 0

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        rect = self._paint_frame(painter)
        left, right = int(rect.left()) + 16, int(rect.right()) - 16
        painter.setFont(self._bold(30))
        painter.setPen(QColor(theme.TEXT))
        total = str(self.total)
        width = painter.fontMetrics().horizontalAdvance(total)
        middle = Qt.AlignmentFlag.AlignVCenter
        painter.drawText(QRect(left, 8, width + 4, 40), middle, total)
        x = left + width + 12
        painter.setFont(self._bold())
        painter.drawText(QRect(x, 8, right - x, 20), middle, "câu hỏi")
        painter.setFont(self.font())
        painter.setPen(QColor(theme.TEXT_MUTED))
        painter.drawText(QRect(x, 28, right - x, 20), middle, f"{self.approved} đã duyệt")
        # Chú giải nằm sát dưới, thanh tỷ lệ ở giữa phần còn lại.
        rows = 3 if self.height() >= 128 else 1
        legend = self.height() - 8 - 20 * rows
        _paint_level_bar(painter, QRectF(left, (52 + legend) / 2 - 3, right - left, 7), self.counts)
        for index, (level, name) in enumerate(LEVELS.items()):
            if rows == 3:
                cell = QRect(left, legend + 20 * index, right - left, 20)
                text = name
            else:
                step = (right - left) // 3
                cell = QRect(left + step * index, legend, step - 6, 20)
                text = str(self.counts[level])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(LEVEL_COLORS[level][2]))
            painter.drawEllipse(QRectF(cell.left(), cell.center().y() - 4, 9, 9))
            painter.setPen(QColor(theme.TEXT))
            painter.drawText(cell.adjusted(16, 0, 0, 0), middle, text)
            if rows == 3:
                painter.drawText(
                    cell, Qt.AlignmentFlag.AlignRight | middle, str(self.counts[level])
                )


class Overview(QWidget):
    """Ô toàn bộ ngân hàng và lưới các chủ đề."""

    selected = Signal(object)  # id chủ đề, None là tất cả

    def __init__(self):
        super().__init__()
        self.summary = SummaryTile()
        self.summary.clicked.connect(lambda: self.selected.emit(None))
        self.tiles: list[TopicTile] = []
        layout = QHBoxLayout(self)
        layout.setContentsMargins(24, 10, 24, 0)
        layout.setSpacing(10)
        layout.addWidget(self.summary)
        self._area = QScrollArea()
        self._area.setWidgetResizable(True)
        self._area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout.addWidget(self._area, 1)
        self._tile_height = 0
        self.set_compact(False)

    def set_compact(self, compact: bool) -> None:
        """Cửa sổ thấp thì thu nhỏ ô để dành chỗ cho bảng."""
        height = 56 if compact else 64
        if height == self._tile_height:
            return
        self._tile_height = height
        self.summary.setFixedWidth(200 if compact else 272)
        self.setFixedHeight(2 * height + 10 + 10)
        for tile in self.tiles:
            tile.setFixedHeight(height)

    def set_data(self, topics: list[Topic], questions: list[Question]) -> None:
        content = QWidget()
        grid = QGridLayout(content)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(10)
        self.tiles = []
        for column in range(TILES_PER_ROW):
            grid.setColumnStretch(column, 1)
        for index, topic in enumerate(topics):
            tile = TopicTile(topic)
            tile.setFixedHeight(self._tile_height)
            tile.counts = level_counts(q for q in questions if q.topic_id == topic.id)
            tile.clicked.connect(lambda _=False, i=topic.id: self.selected.emit(i))
            grid.addWidget(tile, index // TILES_PER_ROW, index % TILES_PER_ROW)
            self.tiles.append(tile)
        grid.setRowStretch(grid.rowCount(), 1)
        self._area.setWidget(content)
        self.summary.counts = level_counts(questions)
        self.summary.approved = sum(q.approved for q in questions)
        self.summary.update()

    def select(self, topic_id: int | None) -> None:
        self.summary.setChecked(topic_id is None)
        for tile in self.tiles:
            tile.setChecked(tile.topic.id == topic_id)


class QuestionsPage(QWidget):
    back = Signal()

    def __init__(self, repository):
        super().__init__()
        self.repo = repository
        self._all: list[Question] = []
        self._topic_id: int | None = None
        self._sort = ("id", False)
        self._updating = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 0, 4, 0)
        outer.setSpacing(0)
        header = PageHeader(
            "Ngân hàng câu hỏi",
            "Phân loại theo chủ đề và mức độ",
            button("Chủ đề", "layers", on_click=self.manage_topics),
            button("Câu mẫu", "library-big", on_click=self.load_samples),
            button("Nhập Excel", "file-up", on_click=self.import_excel),
            button("Thêm câu hỏi", "plus", "primary", self.add),
        )
        header.back.connect(self.back)
        outer.addWidget(header)
        self.overview = Overview()
        self.overview.selected.connect(self.select_topic)
        outer.addWidget(self.overview)
        panel = Panel(padding=0)
        panel.body.setSpacing(0)
        panel.body.setContentsMargins(*[SHADOW_MARGIN + 1] * 4)
        outer.addWidget(panel, 1)

        filters = QHBoxLayout()
        filters.setContentsMargins(16, 14, 16, 10)
        filters.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Tìm trong câu hỏi, phương án, nguồn…")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(
            icons.icon("search", theme.TEXT_MUTED), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search.textChanged.connect(self._apply)
        filters.addWidget(self.search, 1)
        self.level_box = self._filter_box("Lọc theo mức độ")
        fill_filter(self.level_box, "Mọi mức độ", [(name, key) for key, name in LEVELS.items()])
        self.status_box = self._filter_box("Lọc theo trạng thái")
        fill_filter(
            self.status_box, "Mọi trạng thái", [(name, key) for key, name in STATUSES.items()]
        )
        filters.addWidget(self.level_box)
        filters.addWidget(self.status_box)
        self.clear_button = button(
            "", "rotate-ccw", "icon", self.clear_filters, "Bỏ tìm kiếm và bộ lọc"
        )
        filters.addWidget(self.clear_button)
        panel.body.addLayout(filters)

        self.model = RowModel(COLUMNS, _cells)
        self.table = RowTable(self.model, QuestionDelegate(), CONTENT)
        self.table.delegate.triggered.connect(self._act)
        self.table.opened.connect(self.view)
        self.table.sorted.connect(self._sort_by)
        self.table.selectionModel().selectionChanged.connect(self._selection_changed)
        self.table.show_sort(-1, False)
        self.sample_button = button("Nạp bộ câu mẫu", "library-big", "primary", self.load_samples)
        self.empty = EmptyState("questions", self.sample_button)
        self.content = QStackedWidget()
        self.content.addWidget(self.table)
        self.content.addWidget(self.empty)
        panel.body.addWidget(self.content, 1)

        foot_widget = QWidget()
        foot_widget.setFixedHeight(58)
        foot = QHBoxLayout(foot_widget)
        foot.setContentsMargins(20, 8, 16, 8)
        self.status = label("", "muted")
        foot.addWidget(self.status)
        foot.addStretch()
        self.delete_button = button(
            "Xóa", "trash-2", "danger", lambda: self.delete(self._selected())
        )
        self.approve_button = button("Duyệt", "badge-check", on_click=self.approve)
        foot.addWidget(self.delete_button)
        foot.addWidget(self.approve_button)
        panel.body.addWidget(foot_widget)

        QShortcut(QKeySequence.StandardKey.Find, self, self.search.setFocus)
        for key, action in (
            (QKeySequence.StandardKey.Delete, lambda: self.delete(self._selected())),
            (Qt.Key.Key_Return, self._view_current),
            (Qt.Key.Key_Enter, self._view_current),
        ):
            QShortcut(
                QKeySequence(key),
                self.table,
                action,
                context=Qt.ShortcutContext.WidgetShortcut,
            )

    def _filter_box(self, name: str) -> QComboBox:
        box = QComboBox()
        box.setAccessibleName(name)
        box.setToolTip(name)
        box.setMinimumWidth(170)
        box.currentIndexChanged.connect(self._apply)
        return box

    def resizeEvent(self, event) -> None:
        self.overview.set_compact(self.height() < 660)
        super().resizeEvent(event)

    # --- Dữ liệu ---

    def on_show(self) -> None:
        self.reload()
        self.table.setFocus()

    def reload(self, focus_id: int | None = None) -> None:
        self._all = self.repo.questions()
        topics = self.repo.topics()
        if self._topic_id not in {topic.id for topic in topics}:
            self._topic_id = None
        self.overview.set_data(topics, self._all)
        self._apply()
        if focus_id is not None:
            self.table.reveal(focus_id)

    def criteria(self) -> QuestionFilter:
        return QuestionFilter(
            keyword=" ".join(self.search.text().split()),
            topic_id=self._topic_id,
            level=self.level_box.currentData(),
            status=self.status_box.currentData(),
        )

    def _apply(self) -> None:
        if self._updating:
            return
        criteria = self.criteria()
        rows = sort_questions(filter_questions(self._all, criteria), *self._sort)
        self.overview.select(self._topic_id)
        self.table.setColumnHidden(TOPIC, self._topic_id is not None)
        self.model.set_rows(rows)
        total = len(self._all)
        if not criteria.active:
            self.status.setText(f"Tổng số {total} câu hỏi")
        else:
            self.status.setText(f"Tìm thấy {len(rows)} trong {total} câu hỏi")
        self.clear_button.setEnabled(criteria.active)
        self.sample_button.setVisible(not total)
        if total:
            self.empty.set_text(
                "Không tìm thấy câu hỏi phù hợp", "Thử từ khóa khác hoặc bỏ bớt điều kiện lọc."
            )
        else:
            self.empty.set_text(
                "Ngân hàng chưa có câu hỏi",
                "Nạp bộ câu mẫu có sẵn, nhập từ Excel hoặc soạn từng câu.",
            )
        self.content.setCurrentWidget(self.table if rows else self.empty)
        self._selection_changed()

    def select_topic(self, topic_id: int | None) -> None:
        """Bấm lại chủ đề đang chọn thì bỏ chọn."""
        self._topic_id = None if topic_id == self._topic_id else topic_id
        self._apply()

    def _sort_by(self, column: int) -> None:
        """Bấm tiêu đề lần lượt: tăng dần, giảm dần, về thứ tự nhập."""
        field = COLUMNS[column][1]
        if field:
            current, descending = self._sort
            if field != current:
                self._sort = (field, False)
            else:
                self._sort = ("id", False) if descending else (field, True)
            self._apply()
        field, descending = self._sort
        index = next((i for i, c in enumerate(COLUMNS) if c[1] == field), -1)
        self.table.show_sort(index, descending)

    def clear_filters(self) -> None:
        self._updating = True  # chỉ lọc lại một lần, sau khi đã bỏ hết điều kiện
        self.search.clear()
        self.level_box.setCurrentIndex(0)
        self.status_box.setCurrentIndex(0)
        self._topic_id = None
        self._updating = False
        self._apply()

    def _selected(self) -> list[Question]:
        return self.table.selected()

    def _to_approve(self) -> list[Question]:
        """Các câu chờ duyệt trong phần đang chọn; không chọn nhiều thì lấy cả bảng."""
        selected = self._selected()
        rows = selected if len(selected) > 1 else self.model.rows
        return [q for q in rows if not q.approved]

    def _selection_changed(self) -> None:
        count = len(self._selected())
        self.delete_button.setVisible(count > 1)
        self.delete_button.setText(f"Xóa {count} câu đã chọn")
        drafts = len(self._to_approve())
        self.approve_button.setVisible(drafts > 0)
        scope = "đã chọn" if count > 1 else "đang hiện"
        self.approve_button.setText(f"Duyệt {drafts} câu {scope}")

    # --- Thao tác ---

    def _act(self, name: str, row: int) -> None:
        if name == "delete":
            self.delete([self.model.rows[row]])
        else:
            {"view": self.view, "edit": self.edit}[name](row)

    def _view_current(self) -> None:
        index = self.table.currentIndex()
        if index.isValid():
            self.view(index.row())

    def view(self, row: int) -> None:
        dialog = QuestionViewDialog(self, self.repo, self.model.rows, row)
        dialog.exec()
        if dialog.changed:
            self.reload(focus_id=dialog.current.id)
        if dialog.edit_requested:
            self._open_editor(dialog.current)

    def add(self) -> None:
        self._open_editor(None)

    def edit(self, row: int) -> None:
        self._open_editor(self.model.rows[row])

    def _open_editor(self, question: Question | None) -> None:
        topic = next((t.name for t in self.repo.topics() if t.id == self._topic_id), "")
        dialog = QuestionDialog(self, self.repo, self._all, question, topic)
        if not dialog.exec():
            return
        if question is None:
            self.clear_filters()
        self.reload(focus_id=dialog.saved_id)
        dialogs.toast(self, "Đã thêm câu hỏi" if question is None else "Đã lưu câu hỏi")

    def approve(self) -> None:
        questions = self._to_approve()
        if not questions:
            return
        text = (
            "Câu đã duyệt được dùng để tạo đề và chấm điểm. "
            "Hãy chắc chắn nội dung và đáp án đã được cán bộ kiểm tra."
        )
        title = f"Duyệt {len(questions)} câu hỏi?"
        if dialogs.confirm(self, "question", title, text, "Duyệt"):
            self.repo.set_status([q.id for q in questions], APPROVED)
            self.reload()
            dialogs.toast(self, f"Đã duyệt {len(questions)} câu hỏi")

    def delete(self, questions: list[Question]) -> None:
        if not questions:
            return
        one = len(questions) == 1
        title = "Xóa câu hỏi này?" if one else f"Xóa {len(questions)} câu hỏi?"
        detail = questions[0].content if one else "Các câu đang chọn sẽ bị xóa."
        text = f"{detail}\nCâu hỏi đã xóa không khôi phục được trong phần mềm."
        if dialogs.confirm(self, "delete", title, text, "Xóa"):
            self.repo.delete([q.id for q in questions])
            self.reload()
            dialogs.toast(self, f"Đã xóa {len(questions)} câu hỏi", "delete")

    def manage_topics(self) -> None:
        TopicsDialog(self, self.repo).exec()
        self.reload()

    def load_samples(self) -> None:
        samples = sample_questions()
        text = (
            "Câu mẫu soạn từ nguồn công khai, có giải thích và nguồn, được đưa vào ở trạng thái "
            "Chờ duyệt. Câu đã có trong ngân hàng được bỏ qua."
        )
        title = f"Nạp {len(samples)} câu mẫu?"
        if not dialogs.confirm(self, "question", title, text, "Nạp câu mẫu"):
            return
        added = self.repo.add_missing(samples)
        self.clear_filters()
        self.reload()
        if added:
            text = f"Đã thêm {added} câu. Hãy xem và duyệt trước khi dùng để tạo đề."
            dialogs.inform(self, "success", "Nạp câu mẫu thành công", text)
        else:
            dialogs.toast(self, "Ngân hàng đã có đủ bộ câu mẫu", "info")

    def import_excel(self) -> None:
        dialog = QuestionImportDialog(self, self.repo)
        if dialog.exec():
            self.clear_filters()
            self.reload()
            text = f"Đã thêm {dialog.imported} câu ở trạng thái Chờ duyệt."
            dialogs.inform(self, "success", "Nhập câu hỏi thành công", text)

    def sizeHint(self) -> QSize:
        return QSize(1000, 560)
