"""Tạo biểu mẫu và đọc danh sách chiến sĩ từ Excel."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from app.core.roster import FIELD_LABELS, Soldier, SoldierInput
from app.core.vietnamese import fold, normalize_text
from app.importers.excel import find_columns, formula_fields, new_template, read_rows

MAX_ROWS = 500


@dataclass
class ImportRow:
    excel_row: int
    data: SoldierInput
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def write_template(path: Path) -> None:
    new_template(
        "Danh sách",
        "BIỂU MẪU NHẬP DANH SÁCH CHIẾN SĨ",
        "Điền từ dòng 5. Họ và tên là bắt buộc. Mỗi tệp dùng cho một đơn vị, ví dụ một trung đội.",
        tuple(zip(FIELD_LABELS.values(), (30, 16, 20, 38, 22), strict=True)),
        rows=50,
    ).save(path)


def _header_names() -> dict[str, str]:
    names = {fold(label): name for name, label in FIELD_LABELS.items()}
    return {**names, "tieu doi": "squad", "khau doi": "squad"}


def read_soldiers(path: Path, existing: Iterable[Soldier] = ()) -> list[ImportRow]:
    """Đọc và kiểm tra từng dòng. `existing` là chiến sĩ đã có trong đơn vị nhận."""
    rows = read_rows(path)
    try:
        header, columns = find_columns(rows, _header_names(), ["full_name"])
    except LookupError as error:
        raise ValueError(
            "Không tìm thấy cột Họ và tên. Hãy tải biểu mẫu và điền theo mẫu."
        ) from error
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
        item = ImportRow(offset, SoldierInput.clean(**values))
        item.errors += [f"{FIELD_LABELS[n]} đang là công thức" for n in formula_fields(values)]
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
