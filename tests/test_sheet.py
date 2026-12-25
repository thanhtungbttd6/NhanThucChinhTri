"""In phiếu ra ảnh, tô giả, bóp méo như ảnh chụp rồi đọc lại."""

from datetime import date

import cv2
import numpy as np
import pypdfium2
import pytest
from PySide6.QtGui import QImage

from app.core.exams import Exam, ExamQuestion, Paper, Variant, VariantItem, sheet_code
from app.core.questions import LETTERS
from app.sheet import layout as sl
from app.sheet import render
from app.sheet.reader import load_image, read_sheet

DPI = 220
PAPERS = [
    Paper(1, 1, "Nguyễn Văn Giả", "Trung đội 1", "101"),
    Paper(2, 112, "Công Tằng Tôn Nữ Nguyễn Hoàng Thị Tên Rất Dài Để Thử", "Trung đội 2", "102"),
]


def make_exam(count=30):
    return Exam(1, "ABC234", "Đợt thử", "Đại đội giả", date(2026, 12, 26), 45, count, 2, 2)


def make_variants(count):
    items = tuple(
        VariantItem(
            ExamQuestion(n, "Chủ đề", 1, f"Nội dung {n} " * (1 + n % 9), ("a", "b", "c", "d"), "A"),
            "BADC",
        )
        for n in range(count)
    )
    return [Variant("101", items), Variant("102", items)]


def printed(exam, paper):
    image = render.page_image(lambda canvas: render.draw_sheet(canvas, exam, paper), DPI)
    image = image.convertToFormat(QImage.Format.Format_Grayscale8)
    data = np.frombuffer(image.constBits(), np.uint8)
    return data.reshape(image.height(), image.bytesPerLine())[:, : image.width()].copy()


def shade(page, layout, question, option, rng, radius=2.5, ink=60):
    x, y = layout.bubble(question, option)
    scale = DPI / 25.4
    center = (
        round((sl.FRAME_LEFT + x + rng.uniform(-0.3, 0.3)) * scale),
        round((sl.FRAME_TOP + y + rng.uniform(-0.3, 0.3)) * scale),
    )
    cv2.circle(page, center, round(radius * scale), ink, -1, cv2.LINE_AA)


def photograph(page, rng, angle=0.0):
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
    done, data = cv2.imencode(".jpg", np.clip(photo, 0, 255).astype(np.uint8), [1, 75])
    assert done
    return cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)


def test_nothing_overlaps_on_sheet():
    for layout in sl.LAYOUTS:
        assert sl.FRAME_TOP + layout.height + sl.BORDER_GAP < sl.PAGE_HEIGHT - 10
        blocks = [(x, y, sl.MARKER_SIZE) for x, y in layout.markers.values()]
        blocks.append((sl.QR_LEFT, sl.QR_TOP, sl.QR_SIZE))
        for question in range(layout.capacity):
            for option in range(4):
                cx, cy = layout.bubble(question, option)
                assert cx + sl.BUBBLE_RADIUS < sl.FRAME_WIDTH - 2
                for x, y, size in blocks:
                    dx = max(x - cx, 0, cx - x - size)
                    dy = max(y - cy, 0, cy - y - size)
                    assert (dx**2 + dy**2) ** 0.5 > sl.BUBBLE_RADIUS + 1
    ids = [marker for layout in sl.LAYOUTS for marker in layout.markers]
    assert len(set(ids)) == len(ids)


@pytest.mark.parametrize("count", [5, 30, 31, 45, 60])
@pytest.mark.parametrize("angle", [0, 7, 90, 180])
def test_photographed_sheet_reads_back(app, count, angle):
    rng = np.random.default_rng(count * 1000 + angle)
    exam, paper, layout = make_exam(count), PAPERS[angle % 2], sl.layout_for(count)
    page = printed(exam, paper)
    answers = rng.integers(0, 4, count)
    for question, option in enumerate(answers):
        shade(page, layout, question, int(option), rng, ink=int(rng.integers(20, 90)))
    scan = read_sheet(photograph(page, rng, angle))
    assert scan.layout == layout
    marked = scan.fill > 0.5
    expected = np.zeros_like(marked)
    expected[np.arange(count), answers] = True
    assert (marked == expected).all()
    # Ô có tô và ô trống phải cách xa nhau, không chỉ vừa qua ngưỡng.
    assert scan.fill[expected].min() > 0.8 and scan.fill[~expected].max() < 0.2
    assert scan.code == sheet_code(exam.uid, paper.number)


def test_blank_and_double_marks_are_visible(app):
    rng = np.random.default_rng(1)
    exam, layout = make_exam(), sl.layout_for(30)
    page = printed(exam, PAPERS[0])
    shade(page, layout, 1, 0, rng)
    shade(page, layout, 1, 3, rng)
    fill = read_sheet(photograph(page, rng)).fill > 0.5
    assert not fill[0].any() and fill[1].tolist() == [True, False, False, True]


def test_missing_corner_is_reported(app, tmp_path):
    page = printed(make_exam(), PAPERS[0])
    page[:, -round(30 / 25.4 * DPI) :] = 255
    with pytest.raises(ValueError, match="4 góc"):
        read_sheet(page)
    broken = tmp_path / "ảnh hỏng.jpg"
    broken.write_bytes(b"x")
    with pytest.raises(ValueError):
        load_image(broken)


def pdf_text(path):
    with pypdfium2.PdfDocument(path) as pdf:
        return [page.get_textpage().get_text_bounded() for page in pdf]


@pytest.mark.parametrize("duplex", [False, True])
def test_pdf_has_every_person_and_question(app, tmp_path, duplex):
    exam, variants = make_exam(45), make_variants(45)
    path = tmp_path / "Đề đầy đủ.pdf"
    render.write_pdf(
        path, exam.name, lambda c: render.full_set_pages(c, exam, variants, PAPERS, duplex)
    )
    pages = pdf_text(path)
    if duplex:
        assert len(pages) % 4 == 0 or len(pages) % 2 == 0
        assert not pages[1].strip()  # mặt sau phiếu để trắng
    text = "\n".join(pages)
    assert text.count("Nguyễn Văn Giả") >= 2
    for number in range(1, 46):
        assert text.count(f"Câu {number}.") == len(PAPERS)
    assert not list(tmp_path.glob("*.tmp"))


def test_printed_pdf_reads_back(app, tmp_path):
    """Đọc thẳng từ tệp PDF, vì đó là bản thật sự đem in."""
    path = tmp_path / "phieu.pdf"
    render.write_pdf(path, "Phiếu", lambda c: render.sheets_pages(c, make_exam(60), PAPERS))
    with pypdfium2.PdfDocument(path) as pdf:
        for page, paper in zip(pdf, PAPERS, strict=True):
            image = page.render(scale=DPI / 72, grayscale=True).to_numpy()
            scan = read_sheet(image.reshape(image.shape[:2]).copy())
            assert scan.code == sheet_code("ABC234", paper.number)
            assert scan.fill.max() < 0.2


def test_answer_key_page(app, tmp_path):
    exam, variants = make_exam(60), make_variants(60)
    path = tmp_path / "dap-an.pdf"
    render.write_pdf(path, "Đáp án", lambda c: render.answer_pages(c, exam, variants))
    pages = pdf_text(path)
    assert len(pages) == 1 and "101" in pages[0] and "102" in pages[0]
    assert {item.answer for item in variants[0].items} == {LETTERS[1]}
