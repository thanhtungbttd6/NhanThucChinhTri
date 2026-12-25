"""Tạo ảnh phiếu tô giả cho đợt kiểm tra mới nhất, để thử phần Chấm phiếu khi chưa in được.

Chạy: python tools/fake_photos.py [thư mục lưu]
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.core.exams import Exam, Paper  # noqa: E402
from app.core.questions import LETTERS  # noqa: E402
from app.sheet import layout as sl  # noqa: E402
from app.sheet import render  # noqa: E402

DPI = 220


def printed(exam: Exam, paper: Paper) -> np.ndarray:
    """Ảnh xám của phiếu như vừa in ra."""
    image = render.page_image(lambda canvas: render.draw_sheet(canvas, exam, paper), DPI)
    image = image.convertToFormat(QImage.Format.Format_Grayscale8)
    data = np.frombuffer(image.constBits(), np.uint8)
    return data.reshape(image.height(), image.bytesPerLine())[:, : image.width()].copy()


def shade(page, layout, question: int, option: int, rng, radius=2.5, ink=60) -> None:
    """Tô một ô, lệch tâm một chút như tô tay."""
    x, y = layout.bubble(question, option)
    scale = DPI / 25.4
    center = (
        round((sl.FRAME_LEFT + x + rng.uniform(-0.3, 0.3)) * scale),
        round((sl.FRAME_TOP + y + rng.uniform(-0.3, 0.3)) * scale),
    )
    cv2.circle(page, center, round(radius * scale), ink, -1, cv2.LINE_AA)


def photograph(page: np.ndarray, rng, angle: float = 0.0) -> np.ndarray:
    """Nghiêng, phối cảnh, bóng đổ, mờ, nhiễu và nén JPEG."""
    height, width = page.shape
    source = np.float32([(0, 0), (width, 0), (width, height), (0, height)])
    target = source + rng.uniform(-0.05, 0.05, (4, 2)).astype(np.float32) * width
    matrix = cv2.getPerspectiveTransform(source, target + width * 0.15)
    size = (round(width * 1.3), round(height * 1.3))
    photo = cv2.warpPerspective(page, matrix, size, borderValue=90)
    turn = cv2.getRotationMatrix2D((size[0] / 2, size[1] / 2), angle, 0.85)
    photo = cv2.warpAffine(photo, turn, size, borderValue=90)
    light = np.linspace(0.55, 1.0, size[0])[None, :] * np.linspace(1.0, 0.85, size[1])[:, None]
    photo = cv2.GaussianBlur(photo * light, (0, 0), 1.2) + rng.normal(0, 5, photo.shape)
    _, data = cv2.imencode(".jpg", np.clip(photo, 0, 255).astype(np.uint8), [1, 75])
    return cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)


def answered_photo(exam: Exam, paper: Paper, answers: str, rng, angle=0.0) -> np.ndarray:
    """Ảnh chụp một phiếu. Trong `answers`, "-" là bỏ trống, "*" là tô hai ô, "~" là tô mờ."""
    page, layout = printed(exam, paper), sl.layout_for(exam.question_count)
    for question, answer in enumerate(answers):
        if answer in LETTERS:
            shade(page, layout, question, LETTERS.index(answer), rng)
        elif answer == "*":
            shade(page, layout, question, 0, rng)
            shade(page, layout, question, 2, rng)
        elif answer == "~":
            shade(page, layout, question, 1, rng, radius=1.4)
    return photograph(page, rng, angle)


def save(path: Path, image: np.ndarray) -> None:
    path.write_bytes(cv2.imencode(".jpg", image)[1].tobytes())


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
