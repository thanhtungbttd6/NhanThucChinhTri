"""Hộp thoại của danh sách chiến sĩ: hồ sơ, đơn vị, nhập Excel."""

from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from app.core.roster import MAX_LENGTH, RANKS, Soldier, SoldierInput, distinct, rank_key
from app.importers.soldier_excel import ImportRow, read_soldiers, write_template
from app.ui import dialogs
from app.ui.dialogs import OverlayDialog
from app.ui.forms import (
    NameEntry,
    NamesDialog,
    PreviewModel,
    dialog_title,
    pick_excel,
    preview_table,
    save_template,
    set_invalid,
)
from app.ui.widgets import button, label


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
        dialog_title(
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
            set_invalid(widget, key in problems)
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


class SubUnitsDialog(NamesDialog):
    """Thêm, đổi tên, xóa đơn vị trực thuộc đại đội."""

    title = "Đơn vị trực thuộc"
    guide = "Các trung đội và bộ phận trực thuộc đại đội."
    noun = "đơn vị"

    def entries(self) -> list[NameEntry]:
        return [
            NameEntry(u.id, u.name, "users", u.soldier_count, "người")
            for u in self.repo.sub_units()
        ]

    def save_name(self, name: str, entry_id: int | None = None) -> None:
        self.repo.save_sub_unit(name, entry_id)

    def delete_name(self, entry_id: int) -> None:
        self.repo.delete_sub_unit(entry_id)

    def blocked(self, entry: NameEntry) -> str:
        return f"{entry.name} còn {entry.count} chiến sĩ. Hãy chuyển họ sang đơn vị khác."


def _preview_cells(row: ImportRow) -> tuple[str, ...]:
    data = row.data
    return data.full_name, data.rank, data.position, data.squad, data.hometown


class ImportDialog(OverlayDialog):
    """Nhập danh sách từ Excel, xem trước rồi mới ghi."""

    def __init__(self, parent, repository, unit_id: int | None):
        super().__init__(parent, 940)
        self.repo = repository
        self.imported = 0
        self.unit_name = ""
        self._path: Path | None = None
        self.setWindowTitle("Nhập danh sách từ Excel")
        dialog_title(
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

        self.model = PreviewModel(
            ("Họ và tên", "Cấp bậc", "Chức vụ", "Tiểu đội", "Quê quán"), _preview_cells
        )
        self.body.addWidget(preview_table(self.model, (180, 100, 140, 110, 130), parent))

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
        save_template(self, "Bieu mau danh sach chien si.xlsx", write_template)

    def pick(self) -> None:
        path = pick_excel(self)
        if path:
            self.load(path)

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
