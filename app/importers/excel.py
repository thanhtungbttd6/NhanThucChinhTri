"""Phần dùng chung khi đọc và tạo tệp Excel."""

from collections.abc import Iterable, Sequence
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from app.core.vietnamese import fold, normalize_text

FIRST_ROW = 4  # hàng tiêu đề cột trong biểu mẫu
_FONT = "Times New Roman"
_HEADER_SEARCH_ROWS = 15


def new_template(
    sheet_name: str, title: str, guide: str, columns: Sequence[tuple[str, int]], rows: int
) -> Workbook:
    """Biểu mẫu có tên, một dòng hướng dẫn và bảng kẻ sẵn với cột STT ở đầu."""
    columns = (("STT", 7), *columns)
    book = Workbook()
    sheet = book.active
    sheet.title = sheet_name
    for row, text, size, bold in ((1, title, 14, True), (2, guide, 11, False)):
        sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=len(columns))
        cell = sheet.cell(row, 1, text)
        cell.font = Font(name=_FONT, size=size, bold=bold)
        cell.alignment = Alignment(horizontal="center")
    edge = Border(*[Side(style="thin", color="B8B4A8")] * 4)
    for column, (header, width) in enumerate(columns, start=1):
        cell = sheet.cell(FIRST_ROW, column, header)
        cell.font = Font(name=_FONT, size=12, bold=True)
        cell.fill = PatternFill("solid", fgColor="FBEDE5")
        cell.border = edge
        cell.alignment = Alignment(horizontal="center", vertical="center")
        sheet.column_dimensions[cell.column_letter].width = width
        for row in range(FIRST_ROW + 1, FIRST_ROW + rows + 1):
            cell = sheet.cell(row, column)
            cell.border = edge
            cell.font = Font(name=_FONT, size=12)
            cell.alignment = Alignment(vertical="center", wrap_text=True)
    for index in range(1, rows + 1):
        cell = sheet.cell(FIRST_ROW + index, 1, index)
        cell.alignment = Alignment(horizontal="center", vertical="center")
    sheet.freeze_panes = sheet.cell(FIRST_ROW + 1, 1)
    return book


def read_rows(path: Path) -> list[tuple]:
    """Đọc mọi dòng của trang tính đầu tiên."""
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
    return rows


def find_columns(
    rows: list[tuple], names: dict[str, str], required: Iterable[str]
) -> tuple[int, dict[str, int]]:
    """Tìm hàng tiêu đề. `names` ánh xạ tiêu đề đã bỏ dấu sang tên trường."""
    required = set(required)
    for index, row in enumerate(rows[:_HEADER_SEARCH_ROWS]):
        columns: dict[str, int] = {}
        for column, value in enumerate(row):
            name = names.get(fold(normalize_text(value)))
            if name:
                columns.setdefault(name, column)
        if required <= columns.keys():
            return index, columns
    raise LookupError


def formula_fields(values: dict[str, object]) -> list[str]:
    return [n for n, v in values.items() if isinstance(v, str) and v.startswith("=")]
