"""Bảng danh sách dùng chung: vẽ dòng, nhãn, nút thao tác, sắp xếp."""

from collections.abc import Callable

from PySide6.QtCore import (
    QAbstractTableModel,
    QEvent,
    QItemSelectionModel,
    QModelIndex,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QPainter, QPen, QTextLayout
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QStyle,
    QStyledItemDelegate,
    QTableView,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from app.ui import icons, theme
from app.ui.widgets import label

_ACTION_SIZE = 32
_ACTION_STEP = 38


def paint_text(painter: QPainter, area: QRect, text: str, align=Qt.AlignmentFlag.AlignLeft) -> None:
    """Viết chữ trên một dòng, dài quá thì thay phần cuối bằng dấu ba chấm."""
    shown = painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, area.width())
    painter.drawText(area, align | Qt.AlignmentFlag.AlignVCenter, shown)


def paint_two_lines(painter: QPainter, area: QRect, text: str) -> None:
    """Viết chữ trên tối đa hai dòng, canh giữa theo chiều dọc."""
    layout = QTextLayout(text, painter.font())
    layout.beginLayout()
    first = layout.createLine()
    first.setLineWidth(area.width())
    layout.endLayout()
    split = first.textLength()
    lines = [text[:split].rstrip()]
    if text[split:]:
        elide = Qt.TextElideMode.ElideRight
        lines.append(painter.fontMetrics().elidedText(text[split:], elide, area.width()))
    height = 20
    top = area.center().y() - height * len(lines) // 2 + 1
    for index, line in enumerate(lines):
        row = QRect(area.left(), top + index * height, area.width(), height)
        painter.drawText(row, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, line)


def paint_check(painter: QPainter, area: QRect, on: bool) -> None:
    """Ô chọn ở đầu dòng."""
    box = QRectF(area.left(), area.center().y() - 10, 21, 21)
    painter.setPen(QPen(QColor(theme.MOSS if on else theme.BORDER_STRONG), 1.2))
    painter.setBrush(QColor(theme.MOSS if on else theme.SURFACE))
    painter.drawRoundedRect(box, 6, 6)
    if on:
        icons.paint_icon(painter, "check", box.adjusted(3, 3, -3, -3), theme.SURFACE)


def paint_pill(
    painter: QPainter,
    area: QRect,
    text: str,
    color: str = theme.ACCENT_DARK,
    background: str = theme.ACCENT_SOFT,
    icon: str = "",
) -> None:
    """Nhãn bo tròn sát lề trái, có thể kèm icon phía trước."""
    lead = 20 if icon else 0
    width = min(painter.fontMetrics().horizontalAdvance(text) + 22 + lead, area.width())
    pill = QRect(area.left(), area.center().y() - 13, width, 26)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(background))
    painter.drawRoundedRect(pill, 13, 13)
    if icon:
        box = QRectF(pill.left() + 9, pill.center().y() - 7, 15, 15)
        icons.paint_icon(painter, icon, box, color)
    painter.setPen(QColor(color))
    paint_text(painter, pill.adjusted(8 + lead, 0, -8, 0), text, Qt.AlignmentFlag.AlignHCenter)


class RowModel(QAbstractTableModel):
    """Danh sách đối tượng có `id`. `columns` là (tiêu đề, khóa sắp xếp, độ rộng)."""

    def __init__(self, columns: tuple, cells: Callable[[int, object], tuple[str, ...]]):
        super().__init__()
        self.columns = columns
        self._cells = cells
        self.rows: list = []

    def set_rows(self, rows: list) -> None:
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.columns)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return self.columns[section][0]
            if role == Qt.ItemDataRole.TextAlignmentRole:
                side = Qt.AlignmentFlag.AlignLeft
                if section == 0 or self.columns[section][0] == "Thao tác":
                    side = Qt.AlignmentFlag.AlignHCenter
                return side | Qt.AlignmentFlag.AlignVCenter
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole:
            return self._cells(index.row(), self.rows[index.row()])[index.column()]
        return None


class RowDelegate(QStyledItemDelegate):
    """Vẽ nền dòng, cột số thứ tự ở đầu và các nút thao tác ở cột cuối."""

    actions: tuple[tuple[str, str, str], ...] = ()  # (khóa, icon, lời nhắc)
    row_height = 50
    triggered = Signal(str, int)

    def __init__(self):
        super().__init__()
        self.flash_id: int | None = None

    def paint_cell(self, painter: QPainter, option, index, item) -> None:
        """Vẽ nội dung một ô. Lớp con vẽ riêng các cột đặc biệt."""
        paint_text(painter, option.rect.adjusted(12, 0, -8, 0), index.data() or "")

    def paint_number(self, painter: QPainter, option, index, item) -> None:
        """Cột đầu: số thứ tự."""
        painter.setPen(QColor(theme.TEXT_MUTED))
        paint_text(painter, option.rect, index.data(), Qt.AlignmentFlag.AlignHCenter)

    def sizeHint(self, option, index) -> QSize:
        return QSize(80, self.row_height)

    def _action_boxes(self, cell: QRect) -> list[tuple[QRect, str, str, str]]:
        width = _ACTION_STEP * len(self.actions) - (_ACTION_STEP - _ACTION_SIZE)
        left = cell.center().x() - width // 2
        top = cell.center().y() - _ACTION_SIZE // 2
        return [
            (QRect(left + i * _ACTION_STEP, top, _ACTION_SIZE, _ACTION_SIZE), *action)
            for i, action in enumerate(self.actions)
        ]

    @staticmethod
    def _is_actions(index) -> bool:
        return index.column() == index.model().columnCount() - 1

    def paint(self, painter: QPainter, option, index) -> None:
        view: QTableView = option.widget
        item = index.model().rows[index.row()]
        rect = option.rect
        cursor = view.viewport().mapFromGlobal(view.cursor().pos())
        inside = view.viewport().underMouse()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.flash_id == item.id:
            painter.fillRect(rect, QColor(theme.MOSS_SOFT))
        elif option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(rect, QColor(theme.ACCENT_SOFT))
        elif inside and view.indexAt(cursor).row() == index.row():
            painter.fillRect(rect, QColor(theme.SURFACE_ALT))
        painter.setPen(QColor(theme.BORDER))
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        painter.setFont(option.font)
        painter.setPen(QColor(theme.TEXT))
        if index.column() == 0:
            self.paint_number(painter, option, index, item)
        elif self._is_actions(index):
            for box, name, icon, _ in self._action_boxes(rect):
                danger = name == "delete"
                if inside and box.contains(cursor):
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor(theme.DANGER_SOFT if danger else theme.ACCENT_SOFT))
                    painter.drawRoundedRect(box, 9, 9)
                color = theme.DANGER if danger else theme.TEXT_MUTED
                icons.paint_icon(painter, icon, QRectF(box.adjusted(7, 7, -7, -7)), color)
        else:
            self.paint_cell(painter, option, index, item)
        painter.restore()

    def editorEvent(self, event, model, option, index) -> bool:
        if (
            index.isValid()
            and self._is_actions(index)
            and event.type() == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
        ):
            position = event.position().toPoint()
            for box, name, *_ in self._action_boxes(option.rect):
                if box.contains(position):
                    self.triggered.emit(name, index.row())
                    return True
        return False

    def helpEvent(self, event, view, option, index) -> bool:
        if not index.isValid():  # chuột ở vùng trống dưới dòng cuối
            QToolTip.hideText()
            return False
        text = index.data() or ""
        if self._is_actions(index):
            boxes = self._action_boxes(option.rect)
            text = next((tip for box, _, _, tip in boxes if box.contains(event.pos())), "")
        elif view.fontMetrics().horizontalAdvance(text) < option.rect.width() - 24:
            text = ""
        QToolTip.showText(event.globalPos(), text, view)
        return True


class RowTable(QTableView):
    opened = Signal(int)
    sorted = Signal(int)

    def __init__(self, model: RowModel, delegate: RowDelegate, stretch: int):
        super().__init__()
        self.setModel(model)
        self.delegate = delegate
        self.setItemDelegate(delegate)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setShowGrid(False)
        self.setMouseTracking(True)
        self.viewport().installEventFilter(self)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(delegate.row_height)
        self.doubleClicked.connect(self._double_clicked)
        header = self.horizontalHeader()
        header.setMinimumSectionSize(56)
        header.setHighlightSections(False)
        for index, (_, _, width) in enumerate(model.columns):
            self.setColumnWidth(index, width)
        header.setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        header.sectionClicked.connect(self.sorted)

    def _double_clicked(self, index: QModelIndex) -> None:
        if index.column() != index.model().columnCount() - 1:
            self.opened.emit(index.row())

    def restore(self) -> None:
        """Bỏ chọn, cuộn về đầu và trả lại bề rộng cột ban đầu."""
        for index, (_, _, width) in enumerate(self.model().columns):
            self.setColumnWidth(index, width)
        self.clearSelection()
        self.setCurrentIndex(QModelIndex())
        self.scrollToTop()

    def show_sort(self, column: int, descending: bool) -> None:
        order = Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder
        self.horizontalHeader().setSortIndicator(column, order)

    def selected(self) -> list:
        return [self.model().rows[index.row()] for index in self.selectionModel().selectedRows()]

    def reveal(self, item_id: int) -> None:
        """Cuộn tới dòng vừa lưu và làm sáng trong giây lát."""
        row = next((i for i, item in enumerate(self.model().rows) if item.id == item_id), None)
        if row is None:
            return
        index = self.model().index(row, 1)
        self.scrollTo(index, QAbstractItemView.ScrollHint.PositionAtCenter)
        self.selectionModel().setCurrentIndex(index, QItemSelectionModel.SelectionFlag.NoUpdate)
        self.delegate.flash_id = item_id
        self.viewport().update()
        QTimer.singleShot(1800, self, self._end_flash)

    def _end_flash(self) -> None:
        self.delegate.flash_id = None
        self.viewport().update()

    def eventFilter(self, watched, event) -> bool:
        if event.type() in (QEvent.Type.MouseMove, QEvent.Type.Leave):
            watched.update()
        return False


class EmptyState(QWidget):
    """Hình minh họa và lời nhắc khi danh sách trống."""

    def __init__(self, art: str, *actions: QWidget):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addStretch()
        center = Qt.AlignmentFlag.AlignCenter
        layout.addWidget(icons.Illustration(art, QSize(180, 144)), alignment=center)
        self.title = label("", "heading")
        self.text = label("", "muted")
        for item in (self.title, self.text):
            layout.addWidget(item, alignment=center)
        layout.addSpacing(8)
        for item in actions:
            layout.addWidget(item, alignment=center)
        layout.addStretch()

    def set_text(self, title: str, text: str) -> None:
        self.title.setText(title)
        self.text.setText(text)
