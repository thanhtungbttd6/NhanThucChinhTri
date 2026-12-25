"""Tạo ảnh phiếu tô giả cho đợt kiểm tra mới nhất, để thử phần Chấm phiếu khi chưa in được.

Chạy: python tools/fake_photos.py [thư mục lưu]
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.core.questions import LETTERS  # noqa: E402
from app.demo.photos import answered_photo, save  # noqa: E402


def main() -> None:
    from app.data.database import Database
    from app.data.exam_repository import ExamRepository
    from app.paths import data_dir
    from app.ui import theme

    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "anh-phieu-gia"
    app = QApplication(sys.argv)
    theme.apply(app)
    database = Database(data_dir() / "data.db")
    repo = ExamRepository(database)
    exams = repo.exams()
    if not exams:
        sys.exit("Chưa có đợt kiểm tra. Hãy tạo đợt trong phần mềm trước.")
    exam = max(exams, key=lambda e: e.id)
    keys = {v.code: "".join(item.answer for item in v.items) for v in repo.variants(exam.id)}
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng()
    for paper in repo.papers(exam.id):
        skill = rng.uniform(0.35, 1.0)
        answers = [
            right if rng.random() < skill else str(rng.choice(list(LETTERS)))
            for right in keys[paper.code]
        ]
        if rng.random() < 0.2:
            answers[rng.integers(len(answers))] = str(rng.choice(list("-*~")))
        image = answered_photo(exam, paper, "".join(answers), rng, rng.uniform(-8, 8))
        save(folder / f"phieu-{paper.number:03d}.jpg", image)
    database.close()
    print(f"Đã tạo {exam.participant_count} ảnh giả của đợt “{exam.name}” trong {folder}")


if __name__ == "__main__":
    main()
