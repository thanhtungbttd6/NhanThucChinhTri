"""Danh sách chiến sĩ: tìm, lọc, sắp xếp, thêm, sửa, xóa, nhập Excel."""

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
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QTableView,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from app.core.roster import (
    Soldier,
    SoldierFilter,
    distinct,
    filter_soldiers,
    rank_key,
    sort_soldiers,
)
from app.ui import dialogs, icons, theme
from app.ui.pages.soldier_dialogs import ImportDialog, SoldierDialog, SubUnitsDialog
from app.ui.widgets import SHADOW_MARGIN, PageHeader, Panel, button, label

# (tiêu đề, khóa sắp xếp, độ rộng)
COLUMNS = (
    ("STT", None, 56),
    ("Họ và tên", "full_name", 240),
    ("Cấp bậc", "rank", 130),
    ("Chức vụ", "position", 150),
    ("Đơn vị", "sub_unit", 130),
    ("Tiểu đội", "squad", 130),
    ("Quê quán", "hometown", 200),
    ("Thao tác", None, 104),
)
NAME, RANK, ACTIONS = 1, 2, 7
STRETCH = 6


class SoldierModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self.rows: list[Soldier] = []

    def set_rows(self, rows: list[Soldier]) -> None:
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return COLUMNS[section][0]
            if role == Qt.ItemDataRole.TextAlignmentRole:
                side = Qt.AlignmentFlag.AlignLeft
                if section in (0, ACTIONS):
                    side = Qt.AlignmentFlag.AlignHCenter
                return side | Qt.AlignmentFlag.AlignVCenter
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        soldier = self.rows[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return (
                str(index.row() + 1),
                soldier.full_name,
                soldier.rank,
                soldier.position,
                soldier.sub_unit_name,
                soldier.squad,
                soldier.hometown,
                "",
            )[index.column()]
        return None


class SoldierDelegate(QStyledItemDelegate):
    """Vẽ dòng: chữ cái đầu của tên, nhãn cấp bậc, nút sửa và xóa."""

    edit = Signal(int)
    delete = Signal(int)

    def __init__(self, view: QTableView):
        super().__init__(view)
        self._view = view
        self.flash_id: int | None = None

    def sizeHint(self, option, index) -> QSize:
        return QSize(80, 50)

    @staticmethod
    def _action_rects(cell: QRect) -> tuple[QRect, QRect]:
        top = cell.center().y() - 16
        left = cell.center().x() - 35
        return QRect(left, top, 32, 32), QRect(left + 38, top, 32, 32)

    def paint(self, painter: QPainter, option, index) -> None:
        soldier: Soldier = index.model().rows[index.row()]
        rect = option.rect
        cursor = self._view.viewport().mapFromGlobal(self._view.cursor().pos())
        inside = self._view.viewport().underMouse()
        hovered = inside and self._view.indexAt(cursor).row() == index.row()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.flash_id == soldier.id:
            painter.fillRect(rect, QColor(theme.MOSS_SOFT))
        elif option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(rect, QColor(theme.ACCENT_SOFT))
        elif hovered:
            painter.fillRect(rect, QColor(theme.SURFACE_ALT))
        painter.setPen(QColor(theme.BORDER))
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())

        text = index.data() or ""
        area = rect.adjusted(12, 0, -8, 0)
        align = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        font = QFont(option.font)
        painter.setPen(QColor(theme.TEXT))
        if index.column() == ACTIONS:
            pencil, trash = self._action_rects(rect)
            for box, name, color, soft in (
                (pencil, "pencil", theme.TEXT_MUTED, theme.ACCENT_SOFT),
                (trash, "trash-2", theme.DANGER, theme.DANGER_SOFT),
            ):
                if inside and box.contains(cursor):
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor(soft))
                    painter.drawRoundedRect(box, 9, 9)
                icons.paint_icon(painter, name, QRectF(box.adjusted(7, 7, -7, -7)), color)
            painter.restore()
            return
        if index.column() == 0:
            painter.setPen(QColor(theme.TEXT_MUTED))
            area, align = rect, Qt.AlignmentFlag.AlignCenter
        elif index.column() == NAME:
            circle = QRect(rect.left() + 12, rect.center().y() - 16, 32, 32)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.MOSS_SOFT))
            painter.drawEllipse(circle)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
            painter.setPen(QColor(theme.MOSS))
            initial = soldier.full_name.split()[-1][0].upper()
            painter.drawText(circle, Qt.AlignmentFlag.AlignCenter, initial)
            painter.setPen(QColor(theme.TEXT))
            area = area.adjusted(44, 0, 0, 0)
        elif index.column() == RANK and text:
            metrics = option.fontMetrics
            width = min(metrics.horizontalAdvance(text) + 22, area.width())
            pill = QRect(area.left(), rect.center().y() - 13, width, 26)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.ACCENT_SOFT))
            painter.drawRoundedRect(pill, 13, 13)
            painter.setPen(QColor(theme.ACCENT_DARK))
            area, align = pill.adjusted(8, 0, -8, 0), Qt.AlignmentFlag.AlignCenter
        painter.setFont(font)
        metrics = painter.fontMetrics()
        shown = metrics.elidedText(text, Qt.TextElideMode.ElideRight, area.width())
        painter.drawText(area, align, shown)
        painter.restore()

    def editorEvent(self, event, model, option, index) -> bool:
        if (
            index.column() == ACTIONS
            and event.type() == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
        ):
            pencil, trash = self._action_rects(option.rect)
            position = event.position().toPoint()
            for box, signal in ((pencil, self.edit), (trash, self.delete)):
                if box.contains(position):
                    signal.emit(index.row())
                    return True
        return False

    def helpEvent(self, event, view, option, index) -> bool:
        text = index.data() or ""
        if index.column() == ACTIONS:
            pencil, trash = self._action_rects(option.rect)
            text = "Sửa" if pencil.contains(event.pos()) else ""
            text = "Xóa" if trash.contains(event.pos()) else text
        elif view.fontMetrics().horizontalAdvance(text) < option.rect.width() - 24:
            text = ""
        QToolTip.showText(event.globalPos(), text, view)
        return True


class SoldiersPage(QWidget):
    back = Signal()

    def __init__(self, repository):
        super().__init__()
        self.repo = repository
        self._all: list[Soldier] = []
        self._sort = ("full_name", False)
        self._updating = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 0, 4, 0)
        outer.setSpacing(0)
        self.header = PageHeader(
            "Danh sách chiến sĩ",
            "Hồ sơ theo trung đội, tiểu đội",
            button("Đơn vị", "building-2", on_click=self.manage_units),
            button("Nhập Excel", "file-up", on_click=self.import_excel),
            button("Thêm chiến sĩ", "user-plus", "primary", self.add),
        )
        self.header.back.connect(self.back)
        outer.addWidget(self.header)
        panel = Panel(padding=0)
        panel.body.setSpacing(0)
        outer.addWidget(panel, 1)

        filters = QHBoxLayout()
        filters.setContentsMargins(16, 16, 16, 12)
        filters.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Tìm họ tên, chức vụ, quê quán…")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(
            icons.icon("search", theme.TEXT_MUTED), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search.textChanged.connect(self._apply)
        filters.addWidget(self.search, 3)
        self.unit_box = self._filter_box("Lọc theo đơn vị")
        self.squad_box = self._filter_box("Lọc theo tiểu đội")
        self.rank_box = self._filter_box("Lọc theo cấp bậc")
        self.position_box = self._filter_box("Lọc theo chức vụ")
        for box in (self.unit_box, self.squad_box, self.rank_box, self.position_box):
            filters.addWidget(box, 2)
        self.clear_button = button(
            "", "rotate-ccw", "icon", self.clear_filters, "Bỏ tìm kiếm và bộ lọc"
        )
        filters.addWidget(self.clear_button)
        panel.body.addLayout(filters)

        self.model = SoldierModel()
        self.table = QTableView()
        self.table.setModel(self.model)
        self.delegate = SoldierDelegate(self.table)
        self.delegate.edit.connect(self.edit)
        self.delegate.delete.connect(lambda row: self.delete([self.model.rows[row]]))
        self.table.setItemDelegate(self.delegate)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setShowGrid(False)
        self.table.setMouseTracking(True)
        self.table.viewport().installEventFilter(self)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(50)
        self.table.doubleClicked.connect(
            lambda index: index.column() != ACTIONS and self.edit(index.row())
        )
        self.table.selectionModel().selectionChanged.connect(self._selection_changed)
        header = self.table.horizontalHeader()
        header.setMinimumSectionSize(56)
        header.setHighlightSections(False)
        for index, (_, _, width) in enumerate(COLUMNS):
            self.table.setColumnWidth(index, width)
        header.setSectionResizeMode(STRETCH, QHeaderView.ResizeMode.Stretch)
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        header.setSortIndicator(NAME, Qt.SortOrder.AscendingOrder)
        header.sectionClicked.connect(self._sort_by)

        self.empty = QWidget()
        empty = QVBoxLayout(self.empty)
        empty.addStretch()
        art = icons.Illustration("soldiers", QSize(180, 144))
        empty.addWidget(art, alignment=Qt.AlignmentFlag.AlignCenter)
        self.empty_title = label("", "heading")
        self.empty_text = label("", "muted")
        for item in (self.empty_title, self.empty_text):
            empty.addWidget(item, alignment=Qt.AlignmentFlag.AlignCenter)
        empty.addStretch()
        self.content = QStackedWidget()
        self.content.addWidget(self.table)
        self.content.addWidget(self.empty)
        panel.body.addWidget(self.content, 1)

        foot = QHBoxLayout()
        foot.setContentsMargins(20, 8, 16, 8)
        self.status = label("", "muted")
        foot.addWidget(self.status)
        foot.addStretch()
        self.delete_button = button("", "trash-2", "danger", lambda: self.delete(self._selected()))
        foot.addWidget(self.delete_button)
        foot_widget = QWidget()
        foot_widget.setLayout(foot)
        foot_widget.setFixedHeight(58)
        panel.body.addWidget(foot_widget)
        panel.body.setContentsMargins(*[SHADOW_MARGIN + 1] * 4)

        QShortcut(QKeySequence.StandardKey.Find, self, self.search.setFocus)
        QShortcut(
            QKeySequence.StandardKey.Delete,
            self.table,
            lambda: self.delete(self._selected()),
            context=Qt.ShortcutContext.WidgetShortcut,
        )

    def _filter_box(self, name: str) -> QComboBox:
        box = QComboBox()
        box.setAccessibleName(name)
        box.setToolTip(name)
        box.setMinimumWidth(120)
        box.setMaxVisibleItems(12)
        box.currentIndexChanged.connect(self._apply)
        return box

    # --- Dữ liệu ---

    def on_show(self) -> None:
        self.reload()
        self.table.setFocus()

    def reload(self, focus_id: int | None = None) -> None:
        self._all = self.repo.soldiers()
        self._fill(self.unit_box, "Mọi đơn vị", [(u.name, u.id) for u in self.repo.sub_units()])
        for box, title, values in (
            (self.squad_box, "Mọi tiểu đội", distinct(s.squad for s in self._all)),
            (self.rank_box, "Mọi cấp bậc", distinct((s.rank for s in self._all), rank_key)),
            (self.position_box, "Mọi chức vụ", distinct(s.position for s in self._all)),
        ):
            self._fill(box, title, [(value, value) for value in values])
        self._apply()
        if focus_id is not None:
            self._reveal(focus_id)

    @staticmethod
    def _fill(box: QComboBox, title: str, items: list[tuple]) -> None:
        current = box.currentData()
        box.blockSignals(True)
        box.clear()
        box.addItem(title, None)
        for text, value in items:
            box.addItem(text, value)
        box.setCurrentIndex(max(0, box.findData(current)) if current is not None else 0)
        box.blockSignals(False)

    def criteria(self) -> SoldierFilter:
        return SoldierFilter(
            keyword=" ".join(self.search.text().split()),
            sub_unit_id=self.unit_box.currentData(),
            rank=self.rank_box.currentData() or "",
            position=self.position_box.currentData() or "",
            squad=self.squad_box.currentData() or "",
        )

    def _apply(self) -> None:
        if self._updating:
            return
        criteria = self.criteria()
        rows = sort_soldiers(filter_soldiers(self._all, criteria), *self._sort)
        self.model.set_rows(rows)
        total = len(self._all)
        self.status.setText(
            f"Tìm thấy {len(rows)} trong {total} chiến sĩ"
            if criteria.active
            else f"Tổng số {total} chiến sĩ"
        )
        self.clear_button.setEnabled(criteria.active)
        if total:
            self.empty_title.setText("Không tìm thấy chiến sĩ phù hợp")
            self.empty_text.setText("Thử từ khóa khác hoặc bỏ bớt điều kiện lọc.")
        else:
            self.empty_title.setText("Chưa có chiến sĩ nào")
            self.empty_text.setText("Bấm Nhập Excel để đưa cả danh sách vào, hoặc thêm từng người.")
        self.content.setCurrentWidget(self.table if rows else self.empty)
        self._selection_changed()

    def _sort_by(self, column: int) -> None:
        field = COLUMNS[column][1]
        header = self.table.horizontalHeader()
        if field:
            current, descending = self._sort
            self._sort = (field, not descending if field == current else False)
            self._apply()
        field, descending = self._sort
        index = next(i for i, c in enumerate(COLUMNS) if c[1] == field)
        order = Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder
        header.setSortIndicator(index, order)

    def clear_filters(self) -> None:
        self._updating = True  # chỉ lọc lại một lần, sau khi đã bỏ hết điều kiện
        self.search.clear()
        for box in (self.unit_box, self.squad_box, self.rank_box, self.position_box):
            box.setCurrentIndex(0)
        self._updating = False
        self._apply()

    def _reveal(self, soldier_id: int) -> None:
        """Cuộn tới dòng vừa lưu và làm sáng trong giây lát."""
        row = next((i for i, s in enumerate(self.model.rows) if s.id == soldier_id), None)
        if row is None:
            return
        index = self.model.index(row, NAME)
        self.table.scrollTo(index, QAbstractItemView.ScrollHint.PositionAtCenter)
        self.table.selectionModel().setCurrentIndex(
            index, QItemSelectionModel.SelectionFlag.NoUpdate
        )
        self.delegate.flash_id = soldier_id
        self.table.viewport().update()
        QTimer.singleShot(1800, self, self._end_flash)

    def _end_flash(self) -> None:
        self.delegate.flash_id = None
        self.table.viewport().update()

    def _selected(self) -> list[Soldier]:
        rows = self.table.selectionModel().selectedRows()
        return [self.model.rows[index.row()] for index in rows]

    def _selection_changed(self) -> None:
        count = len(self.table.selectionModel().selectedRows())
        self.delete_button.setVisible(count > 1)
        self.delete_button.setText(f"Xóa {count} người đã chọn")

    def eventFilter(self, watched, event) -> bool:
        if event.type() in (QEvent.Type.MouseMove, QEvent.Type.Leave):
            watched.update()
        return False

    # --- Thao tác ---

    def add(self) -> None:
        self._open_editor(None)

    def edit(self, row: int) -> None:
        self._open_editor(self.model.rows[row])

    def _open_editor(self, soldier: Soldier | None) -> None:
        dialog = SoldierDialog(self, self.repo, self._all, soldier, self.unit_box.currentData())
        if not dialog.exec():
            return
        if soldier is None:
            self.clear_filters()
        self.reload(focus_id=dialog.saved_id)
        verb = "Đã thêm" if soldier is None else "Đã lưu"
        dialogs.toast(self, f"{verb} {dialog.saved_name}")

    def delete(self, soldiers: list[Soldier]) -> None:
        if not soldiers:
            return
        if len(soldiers) == 1:
            title = "Xóa chiến sĩ này?"
            detail = f"{soldiers[0].full_name}, {soldiers[0].sub_unit_name}."
            done = f"Đã xóa {soldiers[0].full_name}"
        else:
            title = f"Xóa {len(soldiers)} chiến sĩ?"
            names = ", ".join(s.full_name for s in soldiers[:3])
            rest = len(soldiers) - 3
            detail = f"{names} và {rest} người khác." if rest > 0 else f"{names}."
            done = f"Đã xóa {len(soldiers)} chiến sĩ"
        text = f"{detail}\nHồ sơ đã xóa không khôi phục được trong phần mềm."
        if dialogs.confirm(self, "delete", title, text, "Xóa"):
            self.repo.delete(s.id for s in soldiers)
            self.reload()
            dialogs.toast(self, done, "delete")

    def manage_units(self) -> None:
        SubUnitsDialog(self, self.repo).exec()
        self.reload()

    def import_excel(self) -> None:
        dialog = ImportDialog(self, self.repo, self.unit_box.currentData())
        if dialog.exec():
            self.clear_filters()
            self.reload()
            dialogs.inform(
                self,
                "success",
                "Nhập danh sách thành công",
                f"Đã thêm {dialog.imported} chiến sĩ vào {dialog.unit_name}.",
            )
