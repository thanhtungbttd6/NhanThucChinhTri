import pytest
from openpyxl import Workbook, load_workbook

from app.core.roster import Soldier
from app.importers.soldier_excel import read_soldiers, write_template


def fill(path, rows, start=5):
    write_template(path)
    book = load_workbook(path)
    for r, row in enumerate(rows, start=start):
        for c, value in enumerate(row, start=2):
            book.active.cell(r, c, value)
    book.save(path)
    return path


def test_template_round_trip_ignores_empty_rows(tmp_path):
    path = fill(tmp_path / "Danh sách.xlsx", [(" Lê  An ", "Binh nhì", "Chiến sĩ", "Huế")])
    (row,) = read_soldiers(path)
    assert (row.excel_row, row.data.full_name, row.errors) == (5, "Lê An", [])


def test_empty_template_is_reported(tmp_path):
    with pytest.raises(ValueError, match="chưa có chiến sĩ"):
        read_soldiers(fill(tmp_path / "a.xlsx", []))


def test_row_problems(tmp_path):
    an = ("Lê An", "Binh nhì", "Chiến sĩ", "Huế")
    path = fill(
        tmp_path / "a.xlsx",
        [
            an,
            an,
            ("Lê An", "Binh nhì", "Chiến sĩ", "Đà Nẵng"),
            (None, "Binh nhì", "Chiến sĩ", "Huế"),
            ("=A1", "Binh nhì", "Chiến sĩ", "Huế"),
            ("Vũ Cường", "Binh nhì", "Chiến sĩ", "Huế"),
        ],
    )
    known = Soldier(1, "Vũ Cường", "Hạ sĩ", "Chiến sĩ", "Huế", "", 1, "Trung đội 1")
    rows = read_soldiers(path, [known])
    assert [r.errors for r in rows] == [
        [],
        ["Trùng với dòng 5"],
        [],
        ["Thiếu họ và tên"],
        ["Họ và tên đang là công thức"],
        ["Đã có trong đơn vị"],
    ]
    assert rows[2].warnings == ["Trùng họ tên, khác quê quán"]


def test_header_may_be_elsewhere_and_reordered(tmp_path):
    book = Workbook()
    book.active.append(["Quê quán", "Họ và tên", "Khẩu đội"])
    book.active.append(["Huế", "Lê An", "Khẩu đội 1"])
    book.save(tmp_path / "a.xlsx")
    data = read_soldiers(tmp_path / "a.xlsx")[0].data
    assert (data.hometown, data.squad, data.rank) == ("Huế", "Khẩu đội 1", "")


def test_wrong_files_are_rejected(tmp_path):
    Workbook().save(tmp_path / "a.xlsx")
    (tmp_path / "b.xlsx").write_text("không phải excel")
    for name, message in (("a.xlsx", "Họ và tên"), ("b.xlsx", "Không đọc"), ("c.xls", ".xlsx")):
        with pytest.raises(ValueError, match=message):
            read_soldiers(tmp_path / name)
