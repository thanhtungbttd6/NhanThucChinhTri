"""Danh sách chiến sĩ: tìm, lọc, sắp xếp, thêm, sửa, xóa, nhập Excel."""

from fractions import Fraction

from PySide6.QtCore import QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLineEdit,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.grading import EXCELLENT, GRADES, format_score
from app.core.roster import (
    Soldier,
    SoldierFilter,
    distinct,
    filter_soldiers,
    rank_key,
    sort_soldiers,
)
from app.core.statistics import group_people
from app.ui import dialogs, icons, theme
from app.ui.forms import fill_filter
from app.ui.pages.scan_dialogs import GRADE_STYLES
from app.ui.pages.soldier_dialogs import ImportDialog, SoldierDialog, SubUnitsDialog
from app.ui.table import EmptyState, RowDelegate, RowModel, RowTable, paint_pill, paint_text
from app.ui.widgets import SHADOW_MARGIN, PageHeader, Panel, button, label

# (tiêu đề, khóa sắp xếp, độ rộng)
COLUMNS = (
    ("STT", None, 56),
    ("Họ và tên", "full_name", 268),
    ("Cấp bậc", "rank", 116),
    ("Chức vụ", "position", 140),
    ("Đơn vị", "sub_unit", 118),
    ("Tiểu đội", "squad", 108),
    ("Quê quán", "hometown", 180),
    ("Thao tác", None, 104),
)
NAME, RANK, ACTIONS = 1, 2, 7
STRETCH = 6


class SoldierDelegate(RowDelegate):
    """Vẽ dòng: chữ cái đầu của tên, điểm trung bình dưới tên và nhãn cấp bậc."""

    actions = (("edit", "pencil", "Sửa"), ("delete", "trash-2", "Xóa"))
    row_height = 58

    def __init__(self):
        super().__init__()
        self.standings: dict[int, tuple[Fraction, str]] = {}  # id: (điểm trung bình, mức)

    def paint_cell(self, painter: QPainter, option, index, soldier: Soldier) -> None:
        text, rect = index.data() or "", option.rect
        if index.column() == NAME:
            circle = QRect(rect.left() + 12, rect.center().y() - 16, 32, 32)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.MOSS_SOFT))
            painter.drawEllipse(circle)
            font = QFont(option.font)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
            painter.setPen(QColor(theme.MOSS))
            initial = soldier.full_name.split()[-1][0].upper()
            painter.drawText(circle, Qt.AlignmentFlag.AlignCenter, initial)
            painter.setPen(QColor(theme.TEXT))
            area = QRect(rect.left() + 56, rect.center().y() - 23, rect.width() - 64, 24)
            paint_text(painter, area, text)
            painter.setFont(option.font)
            self._paint_standing(painter, area.translated(0, 23), soldier)
        elif index.column() == RANK and text:
            paint_pill(painter, rect.adjusted(12, 0, -8, 0), text)
        else:
            super().paint_cell(painter, option, index, soldier)

    def _paint_standing(self, painter: QPainter, area: QRect, soldier: Soldier) -> None:
        """Điểm trung bình các đợt đã chấm và mức độ nhận thức."""
        painter.setPen(QColor(theme.TEXT_MUTED))
        if soldier.id not in self.standings:
            paint_text(painter, area, "Chưa có điểm")
            return
        average, grade = self.standings[soldier.id]
        text = f"Điểm TB {format_score(average)}"
        paint_text(painter, area, text)
        icon, color, _ = GRADE_STYLES[grade]
        color = theme.MOSS if grade == EXCELLENT else color  # nền sáng nên không dùng chữ trắng
        left = area.left() + painter.fontMetrics().horizontalAdvance(text) + 12
        icons.paint_icon(painter, icon, QRectF(left, area.center().y() - 7, 15, 15), color)
        painter.setPen(QColor(color))
        paint_text(painter, area.adjusted(left - area.left() + 20, 0, 0, 0), GRADES[grade])


def _cells(row: int, soldier: Soldier) -> tuple[str, ...]:
    return (
        str(row + 1),
        soldier.full_name,
        soldier.rank,
        soldier.position,
        soldier.sub_unit_name,
        soldier.squad,
        soldier.hometown,
        "",
    )


class SoldiersPage(QWidget):
    back = Signal()

    def __init__(self, repository, exams, results):
        super().__init__()
        self.repo = repository
        self.exams = exams
        self.results = results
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

        self.model = RowModel(COLUMNS, _cells)
        self.table = RowTable(self.model, SoldierDelegate(), STRETCH)
        self.delegate = self.table.delegate
        self.delegate.triggered.connect(self._act)
        self.table.opened.connect(self.edit)
        self.table.sorted.connect(self._sort_by)
        self.table.selectionModel().selectionChanged.connect(self._selection_changed)
        self.table.show_sort(NAME, False)

        self.empty = EmptyState("soldiers")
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

    def reset(self) -> None:
        """Về mặc định: không lọc, xếp theo tên."""
        self._sort = ("full_name", False)
        self.table.show_sort(*self._sort_position())
        self.clear_filters()
        self.table.restore()

    def on_show(self) -> None:
        self.reload()
        self.table.setFocus()

    def reload(self, focus_id: int | None = None) -> None:
        self._all = self.repo.soldiers()
        marks = self.exams.thresholds()
        people = group_people(self.results.attempts(self.exams.exams()))
        self.delegate.standings = {
            p.id: (p.average, marks.grade(p.average)) for p in people if p.done
        }
        fill_filter(self.unit_box, "Mọi đơn vị", [(u.name, u.id) for u in self.repo.sub_units()])
        for box, title, values in (
            (self.squad_box, "Mọi tiểu đội", distinct(s.squad for s in self._all)),
            (self.rank_box, "Mọi cấp bậc", distinct((s.rank for s in self._all), rank_key)),
            (self.position_box, "Mọi chức vụ", distinct(s.position for s in self._all)),
        ):
            fill_filter(box, title, [(value, value) for value in values])
        self._apply()
        if focus_id is not None:
            self.table.reveal(focus_id)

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
            self.empty.set_text(
                "Không tìm thấy chiến sĩ phù hợp",
                "Thử từ khóa khác hoặc bỏ bớt điều kiện lọc.",
            )
        else:
            self.empty.set_text(
                "Chưa có chiến sĩ nào",
                "Bấm Nhập Excel để đưa cả danh sách vào, hoặc thêm từng người.",
            )
        self.content.setCurrentWidget(self.table if rows else self.empty)
        self._selection_changed()

    def _sort_by(self, column: int) -> None:
        field = COLUMNS[column][1]
        if field:
            current, descending = self._sort
            self._sort = (field, not descending if field == current else False)
            self._apply()
        self.table.show_sort(*self._sort_position())

    def _sort_position(self) -> tuple[int, bool]:
        field, descending = self._sort
        return next(i for i, c in enumerate(COLUMNS) if c[1] == field), descending

    def clear_filters(self) -> None:
        self._updating = True  # chỉ lọc lại một lần, sau khi đã bỏ hết điều kiện
        self.search.clear()
        for box in (self.unit_box, self.squad_box, self.rank_box, self.position_box):
            box.setCurrentIndex(0)
        self._updating = False
        self._apply()

    def _selected(self) -> list[Soldier]:
        return self.table.selected()

    def _selection_changed(self) -> None:
        count = len(self.table.selectionModel().selectedRows())
        self.delete_button.setVisible(count > 1)
        self.delete_button.setText(f"Xóa {count} người đã chọn")

    # --- Thao tác ---

    def _act(self, name: str, row: int) -> None:
        if name == "edit":
            self.edit(row)
        else:
            self.delete([self.model.rows[row]])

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
        text = f"{detail}\nHồ sơ đã xóa không khôi phục được. Kết quả kiểm tra cũ vẫn được giữ."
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
