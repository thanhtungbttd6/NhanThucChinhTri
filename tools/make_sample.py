"""Tạo danh sách chiến sĩ giả để thử phần mềm. Chạy: python tools/make_sample.py"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.demo import write_people  # noqa: E402

if __name__ == "__main__":
    write_people(ROOT / "samples" / "danh-sach-chien-si-gia.xlsx", 30, seed=1)
