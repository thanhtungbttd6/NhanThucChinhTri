"""Hộp thoại của danh sách chiến sĩ: hồ sơ, đơn vị, nhập Excel."""

from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QStandardPaths, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app.core.roster import MAX_LENGTH, RANKS, Soldier, SoldierInput, distinct, rank_key
from app.importers.soldier_excel import ImportRow, read_soldiers, write_template
from app.ui import dialogs, icons, theme
from app.ui.dialogs import OverlayDialog
from app.ui.widgets import button, label

EXCEL_FILTER = "Tệp Excel (*.xlsx)"


def _title(layout: QVBoxLayout, title: str, text: str) -> None:
    layout.addWidget(label(title, "title"))
    layout.addWidget(label(text, "muted", wrap=True))
    layout.addSpacing(4)


def _set_invalid(widget: QWidget, invalid: bool) -> None:
    widget.setProperty("invalid", invalid)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def _unit_box(units, selected: int | None) -> QComboBox:
    box = QComboBox()
    box.addItem("Chọn đơn vị", None)
    for unit in units:
        box.addItem(unit.name, unit.id)
    if selected is not None:
        box.setCurrentIndex(max(0, box.findData(selected)))
    elif len(units) == 1:
        box.setCurrentIndex(1)
    return box


def _documents() -> str:
    return QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)


class SoldierDialog(OverlayDialog):
    """Thêm hoặc sửa một hồ sơ."""

    def __init__(self, parent, repository, soldiers, soldier: Soldier | None, unit_id: int | None):
        super().__init__(parent, 640)
        self.repo = repository
        self.soldier = soldier
        self._soldiers = soldiers
        self.saved_id: int | None = None
        self.saved_name = ""
        self.setWindowTitle("Hồ sơ chiến sĩ")
        _title(
            self.body,
            "Sửa hồ sơ chiến sĩ" if soldier else "Thêm chiến sĩ",
            "Họ và tên, đơn vị là bắt buộc. Các ô khác có thể bổ sung sau.",
        )

        self.inputs: dict[str, QWidget] = {}
        self.errors = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        name = QLineEdit()
        unit = _unit_box(self.repo.sub_units(), soldier.sub_unit_id if soldier else unit_id)
        ranks = distinct([*RANKS[:5], *(s.rank for s in soldiers)], rank_key)
        fields = (
            ("full_name", "Họ và tên *", name),
            ("unit", "Đơn vị *", unit),
            ("rank", "Cấp bậc", self._suggest(ranks)),
            ("squad", "Tiểu đội/Khẩu đội", self._suggest(distinct(s.squad for s in soldiers))),
            ("position", "Chức vụ", self._suggest(distinct(s.position for s in soldiers))),
            ("hometown", "Quê quán", QLineEdit()),
        )
        for index, (key, text, widget) in enumerate(fields):
            cell = QVBoxLayout()
            cell.setSpacing(4)
            caption = label(text, "label")
            caption.setBuddy(widget)
            error = label("", "error")
            cell.addWidget(caption)
            cell.addWidget(widget)
            cell.addWidget(error)
            grid.addLayout(cell, index // 2, index % 2)
            self.inputs[key], self.errors[key] = widget, error
            edit = widget.lineEdit() if isinstance(widget, QComboBox) else widget
            if edit:
                edit.setMaxLength(MAX_LENGTH)
                if soldier:
                    edit.setText(getattr(soldier, key))
        self.body.addLayout(grid)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(button("Hủy", on_click=self.reject))
        save = button("Lưu thay đổi" if soldier else "Thêm chiến sĩ", "check", "primary", self.save)
        save.setDefault(True)
        row.addWidget(save)
        self.body.addLayout(row)
        name.setFocus()

    @staticmethod
    def _suggest(values: list[str]) -> QComboBox:
        box = QComboBox()
        box.setEditable(True)
        box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        box.addItems(values)
        box.setCurrentIndex(-1)
        box.clearEditText()
        return box

    def _value(self, key: str) -> str:
        widget = self.inputs[key]
        return widget.currentText() if isinstance(widget, QComboBox) else widget.text()

    def save(self) -> None:
        item = SoldierInput.clean(
            **{key: self._value(key) for key in self.inputs if key != "unit"},
        )
        unit_id = self.inputs["unit"].currentData()
        problems = item.errors()
        if unit_id is None:
            problems["unit"] = "Chưa chọn đơn vị"
        for key, widget in self.inputs.items():
            self.errors[key].setText(problems.get(key, ""))
            _set_invalid(widget, key in problems)
        if problems:
            self.inputs[next(iter(problems))].setFocus()
            dialogs.sound.play("error")
            return
        if not self._confirm_changes(item, unit_id):
            return
        if self.soldier:
            self.repo.update(self.soldier.id, unit_id, item)
            self.saved_id = self.soldier.id
        else:
            self.saved_id = self.repo.add(unit_id, item)
        self.saved_name = item.full_name
        self.accept()

    def _confirm_changes(self, item: SoldierInput, unit_id: int) -> bool:
        own_id = self.soldier.id if self.soldier else None
        same_name = [
            s
            for s in self._soldiers
            if s.id != own_id
            and s.sub_unit_id == unit_id
            and s.full_name.casefold() == item.full_name.casefold()
        ]
        renamed = not self.soldier or self.soldier.full_name != item.full_name
        moved = self.soldier and self.soldier.sub_unit_id != unit_id
        unit_name = self.inputs["unit"].currentText()
        if same_name and (renamed or moved):
            other = same_name[0]
            detail = ", ".join(v for v in (other.rank, other.squad, other.hometown) if v)
            text = f"{unit_name} đã có {other.full_name}" + (f" ({detail})." if detail else ".")
            if not dialogs.confirm(self, "warning", "Trùng họ tên", text, "Vẫn lưu", "Xem lại"):
                return False
        if moved:
            text = f"{item.full_name}: {self.soldier.sub_unit_name} → {unit_name}"
            return dialogs.confirm(self, "question", "Chuyển đơn vị?", text, "Chuyển")
        return True


class SubUnitsDialog(OverlayDialog):
    """Thêm, đổi tên, xóa đơn vị trực thuộc đại đội."""

    def __init__(self, parent, repository):
        super().__init__(parent, 500)
        self.repo = repository
        self.setWindowTitle("Đơn vị trực thuộc")
        _title(self.body, "Đơn vị trực thuộc", "Các trung đội và bộ phận trực thuộc đại đội.")
        self.list = QListWidget()
        self.list.setMinimumHeight(220)
        self.list.currentItemChanged.connect(self._select)
        self.body.addWidget(self.list)
        row = QHBoxLayout()
        self.name = QLineEdit()
        self.name.setMaxLength(MAX_LENGTH)
        self.name.setPlaceholderText("Tên đơn vị")
        self.name.setAccessibleName("Tên đơn vị")
        row.addWidget(self.name, 1)
        self.rename_button = button("Đổi tên", "pencil", on_click=self.rename)
        row.addWidget(self.rename_button)
        add = button("Thêm", "plus", "primary", self.add)
        add.setDefault(True)
        row.addWidget(add)
        self.body.addLayout(row)
        self.error = label("", "error", wrap=True)
        self.body.addWidget(self.error)
        foot = QHBoxLayout()
        self.delete_button = button("Xóa đơn vị", "trash-2", on_click=self.delete)
        foot.addWidget(self.delete_button)
        foot.addStretch()
        close = button("Đóng", on_click=self.accept)
        close.setAutoDefault(False)
        foot.addWidget(close)
        self.body.addLayout(foot)
        self._reload()

    def _reload(self) -> None:
        self.list.clear()
        for unit in self.repo.sub_units():
            item = QListWidgetItem(
                icons.icon("users", theme.MOSS), f"{unit.name}  ({unit.soldier_count} người)"
            )
            item.setData(Qt.ItemDataRole.UserRole, unit)
            self.list.addItem(item)
        self.name.clear()
        self.error.clear()
        self._select()

    def _current(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _select(self, *_) -> None:
        unit = self._current()
        self.rename_button.setEnabled(unit is not None)
        self.delete_button.setEnabled(unit is not None)
        if unit:
            self.name.setText(unit.name)

    def _run(self, action, message: str) -> None:
        try:
            action()
        except ValueError as error:
            self.error.setText(str(error))
            dialogs.sound.play("error")
            return
        self._reload()
        dialogs.toast(self.parentWidget(), message)

    def add(self) -> None:
        name = self.name.text()
        self._run(lambda: self.repo.save_sub_unit(name), f"Đã thêm {name.strip()}")

    def rename(self) -> None:
        unit, name = self._current(), self.name.text()
        self._run(lambda: self.repo.save_sub_unit(name, unit.id), f"Đã đổi tên thành {name}")

    def delete(self) -> None:
        unit = self._current()
        if unit.soldier_count:
            text = f"{unit.name} còn {unit.soldier_count} chiến sĩ. Hãy chuyển họ sang đơn vị khác."
            dialogs.inform(self, "error", "Chưa xóa được", text)
        elif dialogs.confirm(self, "delete", "Xóa đơn vị này?", unit.name, "Xóa"):
            self._run(lambda: self.repo.delete_sub_unit(unit.id), f"Đã xóa {unit.name}")


class PreviewModel(QAbstractTableModel):
    HEADERS = ("Dòng", "Họ và tên", "Cấp bậc", "Chức vụ", "Tiểu đội", "Quê quán", "Kiểm tra")

    def __init__(self):
        super().__init__()
        self.rows: list[ImportRow] = []

    def set_rows(self, rows: list[ImportRow]) -> None:
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return self.HEADERS[section]
            if role == Qt.ItemDataRole.TextAlignmentRole:
                return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        row = self.rows[index.row()]
        last = index.column() == len(self.HEADERS) - 1
        note = "; ".join(row.errors or row.warnings) or "Hợp lệ"
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            data = row.data
            return (
                str(row.excel_row),
                data.full_name,
                data.rank,
                data.position,
                data.squad,
                data.hometown,
                note,
            )[index.column()]
        if role == Qt.ItemDataRole.DecorationRole and last:
            if row.errors:
                return icons.icon("circle-alert", theme.DANGER)
            if row.warnings:
                return icons.icon("triangle-alert", theme.WARNING)
            return icons.icon("circle-check", theme.MOSS)
        if role == Qt.ItemDataRole.ForegroundRole and row.errors:
            return QColor(theme.DANGER)
        if role == Qt.ItemDataRole.BackgroundRole and row.errors:
            return QColor(theme.DANGER_SOFT)
        return None


class ImportDialog(OverlayDialog):
    """Nhập danh sách từ Excel, xem trước rồi mới ghi."""

    def __init__(self, parent, repository, unit_id: int | None):
        super().__init__(parent, 940)
        self.repo = repository
        self.imported = 0
        self.unit_name = ""
        self._path: Path | None = None
        self.setWindowTitle("Nhập danh sách từ Excel")
        _title(
            self.body,
            "Nhập danh sách từ Excel",
            "Tải biểu mẫu, điền danh sách, chọn đơn vị nhận rồi chọn tệp để xem trước.",
        )
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(button("Tải biểu mẫu", "file-down", on_click=self.save_template))
        row.addStretch()
        row.addWidget(label("Đơn vị nhận", "label"))
        self.unit_box = _unit_box(self.repo.sub_units(), unit_id)
        self.unit_box.setMinimumWidth(190)
        self.unit_box.currentIndexChanged.connect(self._unit_changed)
        row.addWidget(self.unit_box)
        self.pick_button = button("Chọn tệp Excel", "file-spreadsheet", on_click=self.pick)
        row.addWidget(self.pick_button)
        self.body.addLayout(row)

        self.model = PreviewModel()
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setShowGrid(False)
        self.table.setSelectionMode(QTableView.SelectionMode.NoSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setMinimumHeight(min(320, max(160, parent.window().height() - 380)))
        for index, width in enumerate((60, 180, 100, 140, 110, 130)):
            self.table.setColumnWidth(index, width)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self.body.addWidget(self.table)

        foot = QHBoxLayout()
        self.status = label("", "muted", wrap=True)
        foot.addWidget(self.status, 1)
        foot.addWidget(button("Hủy", on_click=self.reject))
        self.import_button = button("Nhập", "check", "primary", self.commit)
        foot.addWidget(self.import_button)
        self.body.addLayout(foot)
        self._refresh()

    def _refresh(self) -> None:
        rows = self.model.rows
        good = sum(not row.errors for row in rows)
        bad = len(rows) - good
        self.pick_button.setEnabled(self.unit_box.currentData() is not None)
        self.import_button.setEnabled(good > 0)
        self.import_button.setText(f"Nhập {good} chiến sĩ" if good else "Nhập")
        if rows:
            text = f"{self._path.name}: {good} dòng hợp lệ"
            text += f", {bad} dòng lỗi sẽ bỏ qua." if bad else "."
        elif self.unit_box.currentData() is None:
            text = "Hãy chọn đơn vị nhận trước."
        else:
            text = "Chưa chọn tệp."
        self.status.setText(text)

    def _unit_changed(self) -> None:
        if self._path and self.unit_box.currentData() is not None:
            self.load(self._path)
        else:
            self.model.set_rows([])
            self._refresh()

    def save_template(self) -> None:
        start = str(Path(_documents()) / "Bieu mau danh sach chien si.xlsx")
        path, _ = QFileDialog.getSaveFileName(self, "Lưu biểu mẫu", start, EXCEL_FILTER)
        if not path:
            return
        try:
            write_template(Path(path))
        except OSError:
            text = "Tệp có thể đang mở trong Excel. Hãy đóng tệp hoặc chọn tên khác."
            dialogs.inform(self, "error", "Không lưu được biểu mẫu", text)
            return
        dialogs.inform(self, "success", "Đã lưu biểu mẫu", path)

    def pick(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Chọn tệp Excel", _documents(), EXCEL_FILTER)
        if path:
            self.load(Path(path))

    def load(self, path: Path) -> None:
        unit_id = self.unit_box.currentData()
        existing = [s for s in self.repo.soldiers() if s.sub_unit_id == unit_id]
        try:
            rows = read_soldiers(path, existing)
        except ValueError as error:
            self._path = None
            self.model.set_rows([])
            self._refresh()
            dialogs.inform(self, "error", "Chưa đọc được danh sách", str(error))
            return
        self._path = path
        self.model.set_rows(rows)
        self._refresh()

    def commit(self) -> None:
        good = [row.data for row in self.model.rows if not row.errors]
        self.imported = self.repo.add_many(self.unit_box.currentData(), good)
        self.unit_name = self.unit_box.currentText()
        self.accept()
