"""Tạo biểu mẫu và đọc danh sách chiến sĩ từ Excel."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from app.core.roster import FIELD_LABELS, Soldier, SoldierInput
from app.core.vietnamese import fold, normalize_text

HEADERS = ("STT", *FIELD_LABELS.values())
MAX_ROWS = 500
_HEADER_SEARCH_ROWS = 15


@dataclass
class ImportRow:
    excel_row: int
    data: SoldierInput
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def write_template(path: Path) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "Danh sách"
    sheet["A1"] = "BIỂU MẪU NHẬP DANH SÁCH CHIẾN SĨ"
    sheet["A2"] = (
        "Điền từ dòng 5. Họ và tên là bắt buộc. Mỗi tệp dùng cho một đơn vị, ví dụ một trung đội."
    )
    for row, size, bold in ((1, 14, True), (2, 11, False)):
        sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=len(HEADERS))
        sheet.cell(row, 1).font = Font(name="Times New Roman", size=size, bold=bold)
        sheet.cell(row, 1).alignment = Alignment(horizontal="center")
    edge = Border(*[Side(style="thin", color="B8B4A8")] * 4)
    for column, header in enumerate(HEADERS, start=1):
        cell = sheet.cell(4, column, header)
        cell.font = Font(name="Times New Roman", size=12, bold=True)
        cell.fill = PatternFill("solid", fgColor="FBEDE5")
        cell.alignment = Alignment(horizontal="center", vertical="center")
        for row in range(4, 55):
            sheet.cell(row, column).border = edge
            if row > 4:
                sheet.cell(row, column).font = Font(name="Times New Roman", size=12)
    for index in range(1, 51):
        sheet.cell(4 + index, 1, index).alignment = Alignment(horizontal="center")
    for letter, width in zip("ABCDEF", (7, 30, 16, 20, 38, 22), strict=True):
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = "A5"
    book.save(path)


def _find_header(rows: list[tuple]) -> tuple[int, dict[str, int]]:
    wanted = {fold(label): name for name, label in FIELD_LABELS.items()}
    for index, row in enumerate(rows[:_HEADER_SEARCH_ROWS]):
        columns = {}
        for column, value in enumerate(row):
            title = fold(normalize_text(value))
            if title.startswith(("tieu doi", "khau doi")):
                title = "tieu doi/khau doi"
            name = wanted.get(title)
            if name:
                columns.setdefault(name, column)
        if "full_name" in columns:
            return index, columns
    raise ValueError("Không tìm thấy cột Họ và tên. Hãy tải biểu mẫu và điền theo mẫu.")


def read_soldiers(path: Path, existing: Iterable[Soldier] = ()) -> list[ImportRow]:
    """Đọc và kiểm tra từng dòng. `existing` là chiến sĩ đã có trong đơn vị nhận."""
    if Path(path).suffix.lower() != ".xlsx":
        raise ValueError("Chỉ nhận tệp Excel đuôi .xlsx. Hãy lưu lại tệp ở định dạng này.")
    try:
        book = load_workbook(path)
        rows = [tuple(row) for row in book.worksheets[0].iter_rows(values_only=True)]
        book.close()
    except PermissionError as error:
        raise ValueError("Không mở được tệp. Hãy đóng tệp trong Excel rồi thử lại.") from error
    except Exception as error:
        raise ValueError(
            "Không đọc được tệp Excel. Tệp có thể bị hỏng hoặc đặt mật khẩu."
        ) from error

    header, columns = _find_header(rows)
    in_database: dict[str, set[str]] = {}
    for soldier in existing:
        in_database.setdefault(soldier.full_name.casefold(), set()).add(soldier.hometown.casefold())
    in_file: dict[str, dict[str, int]] = {}
    result: list[ImportRow] = []

    for offset, raw in enumerate(rows[header + 1 :], start=header + 2):
        values = {name: raw[column] for name, column in columns.items()}
        if not any(normalize_text(v) for v in values.values()):
            continue
        if len(result) >= MAX_ROWS:
            raise ValueError(f"Tệp có hơn {MAX_ROWS} chiến sĩ. Hãy chia thành nhiều tệp.")
        formulas = [
            FIELD_LABELS[name]
            for name, value in values.items()
            if isinstance(value, str) and value.startswith("=")
        ]
        item = ImportRow(offset, SoldierInput.clean(**values))
        item.errors += [f"{label} đang là công thức" for label in formulas]
        item.errors += item.data.errors().values()

        name, home = item.data.full_name.casefold(), item.data.hometown.casefold()
        if name:
            same_in_file = in_file.setdefault(name, {})
            if home in same_in_file:
                item.errors.append(f"Trùng với dòng {same_in_file[home]}")
            elif home in in_database.get(name, ()):
                item.errors.append("Đã có trong đơn vị")
            elif same_in_file or name in in_database:
                item.warnings.append("Trùng họ tên, khác quê quán")
            same_in_file.setdefault(home, offset)
        result.append(item)

    if not result:
        raise ValueError("Tệp chưa có chiến sĩ nào bên dưới hàng tiêu đề.")
    return result
