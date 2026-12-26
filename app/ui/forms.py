"""Phần dùng chung của các hộp thoại nhập liệu và nhập Excel."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QStandardPaths, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app.ui import dialogs, icons, theme
from app.ui.dialogs import OverlayDialog
from app.ui.widgets import button, label

EXCEL_FILTER = "Tệp Excel (*.xlsx)"
MAX_NAME_LENGTH = 100


def dialog_title(layout: QVBoxLayout, title: str, text: str) -> None:
    layout.addWidget(label(title, "title"))
    layout.addWidget(label(text, "muted", wrap=True))
    layout.addSpacing(4)


def set_invalid(widget: QWidget, invalid: bool) -> None:
    widget.setProperty("invalid", invalid)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def fill_filter(box: QComboBox, title: str, items: list[tuple]) -> None:
    """Nạp lại hộp lọc, giữ mục đang chọn nếu còn."""
    current = box.currentData()
    box.blockSignals(True)
    box.clear()
    box.addItem(title, None)
    for text, value in items:
        box.addItem(text, value)
    box.setCurrentIndex(max(0, box.findData(current)) if current is not None else 0)
    box.blockSignals(False)


# --- Tệp Excel ---


def documents() -> str:
    return QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)


_sample_files: Path | None = None


def set_sample_files(folder: Path | None) -> None:
    """Khi xem dữ liệu mẫu, các hộp chọn tệp mở sẵn ở thư mục tệp mẫu."""
    global _sample_files
    _sample_files = folder


def open_folder(place=QStandardPaths.StandardLocation.DocumentsLocation, sample: str = "") -> str:
    """Nơi mở hộp chọn tệp. `sample` là thư mục con dùng khi đang xem dữ liệu mẫu."""
    if _sample_files:
        return str(_sample_files / sample)
    return QStandardPaths.writableLocation(place)


def pick_excel(parent: QWidget) -> Path | None:
    path, _ = QFileDialog.getOpenFileName(parent, "Chọn tệp Excel", open_folder(), EXCEL_FILTER)
    return Path(path) if path else None


def save_template(parent: QWidget, file_name: str, write: Callable[[Path], None]) -> None:
    start = str(Path(documents()) / file_name)
    path, _ = QFileDialog.getSaveFileName(parent, "Lưu biểu mẫu", start, EXCEL_FILTER)
    if not path:
        return
    try:
        write(Path(path))
    except OSError:
        text = "Tệp có thể đang mở trong Excel. Hãy đóng tệp hoặc chọn tên khác."
        dialogs.inform(parent, "error", "Không lưu được biểu mẫu", text)
        return
    dialogs.inform(parent, "success", "Đã lưu biểu mẫu", path)


class PreviewModel(QAbstractTableModel):
    """Các dòng đọc từ Excel, thêm cột số dòng ở đầu và cột kiểm tra ở cuối."""

    def __init__(self, headers: tuple[str, ...], cells: Callable[[object], tuple[str, ...]]):
        super().__init__()
        self._headers = ("Dòng", *headers, "Kiểm tra")
        self._cells = cells
        self.rows: list = []

    def set_rows(self, rows: list) -> None:
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._headers)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return self._headers[section]
            if role == Qt.ItemDataRole.TextAlignmentRole:
                return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        row = self.rows[index.row()]
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            note = "; ".join(row.errors or row.warnings) or "Hợp lệ"
            return (str(row.excel_row), *self._cells(row), note)[index.column()]
        if role == Qt.ItemDataRole.DecorationRole and index.column() == len(self._headers) - 1:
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


def preview_table(model: PreviewModel, widths: tuple[int, ...], parent: QWidget) -> QTableView:
    table = QTableView()
    table.setModel(model)
    table.setShowGrid(False)
    table.setSelectionMode(QTableView.SelectionMode.NoSelection)
    table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(46)
    table.setMinimumHeight(min(320, max(160, parent.window().height() - 380)))
    for index, width in enumerate((60, *widths)):
        table.setColumnWidth(index, width)
    table.horizontalHeader().setSectionResizeMode(len(widths) + 1, QHeaderView.ResizeMode.Stretch)
    return table


# --- Danh mục tên ---


@dataclass(frozen=True)
class NameEntry:
    id: int
    name: str
    icon: str
    count: int
    unit: str


class NamesDialog(OverlayDialog):
    """Thêm, đổi tên, xóa các mục của một danh mục (đơn vị, chủ đề)."""

    title = ""
    guide = ""
    noun = ""

    def __init__(self, parent, repository):
        super().__init__(parent, 500)
        self.repo = repository
        self.setWindowTitle(self.title)
        dialog_title(self.body, self.title, self.guide)
        self.list = QListWidget()
        self.list.setMinimumHeight(220)
        self.list.currentItemChanged.connect(self._select)
        self.body.addWidget(self.list)
        row = QHBoxLayout()
        self.name = QLineEdit()
        self.name.setMaxLength(MAX_NAME_LENGTH)
        self.name.setPlaceholderText(f"Tên {self.noun}")
        self.name.setAccessibleName(f"Tên {self.noun}")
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
        self.delete_button = button(f"Xóa {self.noun}", "trash-2", on_click=self.delete)
        foot.addWidget(self.delete_button)
        foot.addStretch()
        close = button("Đóng", on_click=self.accept)
        close.setAutoDefault(False)
        foot.addWidget(close)
        self.body.addLayout(foot)
        self._reload()

    def entries(self) -> list[NameEntry]:
        raise NotImplementedError

    def save_name(self, name: str, entry_id: int | None = None) -> None:
        raise NotImplementedError

    def delete_name(self, entry_id: int) -> None:
        raise NotImplementedError

    def blocked(self, entry: NameEntry) -> str:
        """Lý do không xóa được một mục đang được dùng."""
        raise NotImplementedError

    def _reload(self) -> None:
        self.list.clear()
        for entry in self.entries():
            item = QListWidgetItem(
                icons.icon(entry.icon, theme.MOSS), f"{entry.name}  ({entry.count} {entry.unit})"
            )
            item.setData(Qt.ItemDataRole.UserRole, entry)
            self.list.addItem(item)
        self.name.clear()
        self.error.clear()
        self._select()

    def _current(self) -> NameEntry | None:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _select(self, *_) -> None:
        entry = self._current()
        self.rename_button.setEnabled(entry is not None)
        self.delete_button.setEnabled(entry is not None)
        if entry:
            self.name.setText(entry.name)

    def _run(self, action: Callable[[], None], message: str) -> None:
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
        self._run(lambda: self.save_name(name), f"Đã thêm {name.strip()}")

    def rename(self) -> None:
        entry, name = self._current(), self.name.text()
        self._run(lambda: self.save_name(name, entry.id), f"Đã đổi tên thành {name}")

    def delete(self) -> None:
        entry = self._current()
        if entry.count:
            dialogs.inform(self, "error", "Chưa xóa được", self.blocked(entry))
        elif dialogs.confirm(self, "delete", f"Xóa {self.noun} này?", entry.name, "Xóa"):
            self._run(lambda: self.delete_name(entry.id), f"Đã xóa {entry.name}")
