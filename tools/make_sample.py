"""Tạo danh sách chiến sĩ giả để thử phần mềm. Chạy: python tools/make_sample.py"""

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from openpyxl import load_workbook  # noqa: E402

from app.importers.soldier_excel import write_template  # noqa: E402

FAMILY = "Nguyễn Trần Lê Phạm Hoàng Vũ Đặng Bùi Đỗ Hồ Ngô Dương".split()
MIDDLE = "Văn Đức Minh Quang Hữu Thanh Xuân Công".split()
GIVEN = (
    "An Bình Cường Dũng Đạt Giang Hải Hùng Khánh Long Nam Phong Quân Sơn Thắng Tuấn Vinh".split()
)
PLACES = ["Hà Nội", "Nghệ An", "Thanh Hóa", "Đà Nẵng", "Huế", "Đồng Nai", "Tây Ninh", "Cần Thơ"]


def people(count: int, seed: int) -> list[tuple]:
    """(họ tên, cấp bậc, chức vụ, quê quán, tiểu đội), toàn bộ là dữ liệu ngẫu nhiên."""
    rng = random.Random(seed)
    names: set[str] = set()
    while len(names) < count:
        names.add(" ".join(map(rng.choice, (FAMILY, MIDDLE, GIVEN))))
    rows = []
    for index, name in enumerate(rng.sample(sorted(names), count)):
        leader = index % 10 == 0
        rank = rng.choice(["Hạ sĩ", "Trung sĩ"] if leader else ["Binh nhì", "Binh nhất"])
        position = "Tiểu đội trưởng" if leader else "Chiến sĩ"
        rows.append((name, rank, position, rng.choice(PLACES), f"Tiểu đội {index // 10 + 1}"))
    return rows


def main() -> None:
    target = ROOT / "samples" / "danh-sach-chien-si-gia.xlsx"
    write_template(target)
    book = load_workbook(target)
    for row, person in enumerate(people(30, seed=1), start=5):
        for column, value in enumerate(person, start=2):
            book.active.cell(row, column, value)
    book.active["A2"] = "DỮ LIỆU GIẢ, chỉ dùng để thử phần mềm"
    book.save(target)


if __name__ == "__main__":
    main()
