"""Vẽ phiếu trả lời, đề và đáp án lên giấy A4 (PDF) hoặc ảnh xem trước."""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
import segno
from PySide6.QtCore import QMarginsF, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPageSize,
    QPainter,
    QPdfWriter,
    QPen,
)

from app import APP_NAME
from app.core.exams import Exam, Paper, Variant, sheet_code
from app.core.questions import LETTERS
from app.sheet import layout as sl

FONT = "Be Vietnam Pro"
DPI = 300
MARGIN = 16.0
CONTENT_WIDTH = sl.PAGE_WIDTH - 2 * MARGIN
BOTTOM = sl.PAGE_HEIGHT - 16.0
INK, GRAY, LINE = "#000000", "#555555", "#999999"
# Chữ trong ô tô phải nhạt hơn ngưỡng đen khi đọc ảnh.
BUBBLE_LETTER = "#A8A8A8"

LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
CENTER = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
WRAP = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap


class Canvas:
    """Bút vẽ nhận tọa độ mm và cỡ chữ point, không phụ thuộc thiết bị."""

    def __init__(self, painter: QPainter, dpi: float):
        self.painter = painter
        self.dpi = dpi
        self.scale = dpi / 25.4
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
        )

    def rect(self, x: float, y: float, width: float, height: float) -> QRectF:
        s = self.scale
        return QRectF(x * s, y * s, width * s, height * s)

    def font(self, size: float, bold: bool = False) -> QFont:
        font = QFont(FONT)
        font.setPixelSize(max(1, round(size / 72 * self.dpi)))
        font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
        font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        return font

    def text(self, x, y, width, height, text, size=10.5, bold=False, align=LEFT, color=INK):
        self.painter.setFont(self.font(size, bold))
        self.painter.setPen(QColor(color))
        self.painter.drawText(self.rect(x, y, width, height), int(align), text)

    def fitted(self, x, y, width, height, text, size, bold=False, align=LEFT) -> None:
        """Thu nhỏ chữ cho vừa một dòng, để tên dài không bị cắt."""
        while size > 6 and self.text_width(text, size, bold) > width:
            size -= 0.5
        self.text(x, y, width, height, text, size, bold, align)

    def text_width(self, text: str, size: float, bold: bool = False) -> float:
        return QFontMetricsF(self.font(size, bold)).horizontalAdvance(text) / self.scale

    def text_height(self, text: str, width: float, size: float, bold: bool = False) -> float:
        area = QRectF(0, 0, width * self.scale, 1e6)
        metrics = QFontMetricsF(self.font(size, bold))
        return metrics.boundingRect(area, int(WRAP), text).height() / self.scale

    def line(self, x1, y1, x2, y2, width=0.25, color=INK) -> None:
        s = self.scale
        self.painter.setPen(QPen(QColor(color), width * s))
        self.painter.drawLine(QPointF(x1 * s, y1 * s), QPointF(x2 * s, y2 * s))

    def box(self, x, y, width, height, radius=0.0, line=0.35, color=INK) -> None:
        self.painter.setPen(QPen(QColor(color), line * self.scale))
        self.painter.setBrush(Qt.BrushStyle.NoBrush)
        r = radius * self.scale
        self.painter.drawRoundedRect(self.rect(x, y, width, height), r, r)

    def circle(self, x, y, radius, line=0.3, fill: str | None = None) -> None:
        self.painter.setPen(QPen(QColor(INK), line * self.scale))
        self.painter.setBrush(QColor(fill) if fill else Qt.BrushStyle.NoBrush)
        r = radius * self.scale
        self.painter.drawEllipse(QPointF(x * self.scale, y * self.scale), r, r)

    def bitmap(self, x, y, size, cells: np.ndarray) -> None:
        """Vẽ ma trận đen trắng (mã góc, QR). Phóng sẵn từng ô để in ra cạnh sắc nét."""
        pixels = np.repeat(np.repeat(cells, 16, axis=0), 16, axis=1)
        side = pixels.shape[0]
        image = QImage(pixels.tobytes(), side, side, side, QImage.Format.Format_Grayscale8)
        self.painter.drawImage(self.rect(x, y, size, size), image)


@lru_cache(maxsize=32)
def _marker_cells(marker_id: int) -> np.ndarray:
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    return cv2.aruco.generateImageMarker(dictionary, marker_id, 6)


def _qr_cells(text: str) -> np.ndarray:
    matrix = segno.make(text, error="h", micro=False, boost_error=False).matrix
    return np.where(np.array(matrix, dtype=np.uint8) > 0, 0, 255).astype(np.uint8)


# --- Phiếu trả lời ---


def draw_sheet(canvas: Canvas, exam: Exam, paper: Paper) -> None:
    layout = sl.layout_for(exam.question_count)
    x0, y0, width = sl.FRAME_LEFT, sl.FRAME_TOP, sl.FRAME_WIDTH
    canvas.fitted(x0, 11, 86, 5, exam.unit.upper(), 9)
    canvas.text(x0 + 90, 11, 90, 5, f"Ngày {exam.exam_date:%d/%m/%Y}", 9, align=RIGHT)
    canvas.text(x0, 17, width, 8, "PHIẾU TRẢ LỜI TRẮC NGHIỆM", 15, True, CENTER)
    canvas.fitted(x0, 25, width, 6, exam.name, 11, align=CENTER)
    guide = (
        "Mỗi câu tô kín một ô bằng bút đen hoặc xanh đậm. "
        "Không viết, không gấp vào bốn góc khung. Khi chụp ảnh, lấy đủ cả khung."
    )
    canvas.fitted(x0, 32, width, 5, guide, 8.5, align=CENTER)

    gap = sl.BORDER_GAP
    canvas.box(x0 - gap, y0 - gap, width + 2 * gap, layout.height + 2 * gap, 1.5, 0.5)
    for marker, (x, y) in layout.markers.items():
        canvas.bitmap(x0 + x, y0 + y, sl.MARKER_SIZE, _marker_cells(marker))

    left = x0 + sl.INFO_LEFT
    code = sheet_code(exam.uid, paper.number)
    for index, (caption, value) in enumerate(
        (("Họ và tên", paper.full_name), ("Đơn vị", paper.unit))
    ):
        top = y0 + index * 8.5
        canvas.text(left, top, 22, 8, caption, 9.5, color=GRAY)
        canvas.fitted(left + 22, top, sl.INFO_WIDTH - 24, 8, value, 14 - 2 * index, True)
    canvas.box(left, y0 + 18.5, 42, 10.5, 1.5)
    canvas.text(left + 3, y0 + 18.5, 16, 10.5, "Mã đề", 9.5, color=GRAY)
    canvas.text(left + 19, y0 + 18.5, 21, 10.5, paper.code, 17, True, CENTER)
    canvas.text(left + 48, y0 + 18.5, 22, 10.5, "Số phiếu", 9.5, color=GRAY)
    canvas.text(left + 66, y0 + 18.5, 40, 10.5, code, 11, True)
    canvas.bitmap(x0 + sl.QR_LEFT, y0 + sl.QR_TOP, sl.QR_SIZE, _qr_cells(sl.QR_PREFIX + code))
    canvas.line(x0, y0 + sl.HEADER_BOTTOM, x0 + width, y0 + sl.HEADER_BOTTOM, 0.25, LINE)

    r = sl.BUBBLE_RADIUS
    columns = -(-exam.question_count // layout.rows)
    for column in range(columns):
        for option, letter in enumerate(LETTERS):
            x, _ = layout.bubble(column * layout.rows, option)
            canvas.text(x0 + x - 4, y0 + sl.LETTERS_Y - 3, 8, 5, letter, 9, True, CENTER)
        if column:
            x = x0 + column * sl.COLUMN_WIDTH + 2
            bottom = y0 + layout.height - sl.MARKER_SIZE - 3
            canvas.line(x, y0 + sl.HEADER_BOTTOM + 2, x, bottom, 0.2, LINE)
    for question in range(exam.question_count):
        x, y = layout.bubble(question, 0)
        canvas.text(x0 + x - 15, y0 + y - 3, 10, 6, str(question + 1), 10, True, RIGHT)
        for option, letter in enumerate(LETTERS):
            x, y = layout.bubble(question, option)
            canvas.circle(x0 + x, y0 + y, r)
            canvas.text(
                x0 + x - r, y0 + y - r, 2 * r, 2 * r, letter, 7, False, CENTER, BUBBLE_LETTER
            )

    # Hình mẫu cách tô, nằm giữa hai mã góc dưới.
    y = y0 + layout.height - sl.MARKER_SIZE / 2
    for x, text, sample in ((48, "Tô đúng", "full"), (92, "", "tick"), (101, "Tô sai", "dot")):
        canvas.circle(x0 + x, y, r, fill=INK if sample == "full" else None)
        if sample == "tick":
            canvas.line(x0 + x - 1.6, y, x0 + x - 0.4, y + 1.5, 0.4)
            canvas.line(x0 + x - 0.4, y + 1.5, x0 + x + 2, y - 2, 0.4)
        elif sample == "dot":
            canvas.circle(x0 + x - 0.4, y + 0.3, 0.8, fill=INK)
        canvas.text(x0 + x + 5, y - 3, 30, 6, text, 9, color=GRAY)


# --- Đề kiểm tra ---

QUESTION_SIZE = 10.5
TITLE_HEIGHT = 47.0
OPTION_GAP = 1.0


@dataclass(frozen=True)
class _Text:
    page: int
    x: float
    y: float
    width: float
    height: float
    text: str
    bold: bool


def _option_columns(canvas: Canvas, options: Sequence[str]) -> int:
    """Phương án ngắn xếp 4 hoặc 2 cột cho đỡ tốn giấy."""
    longest = max(canvas.text_width(text, QUESTION_SIZE) for text in options) + 3
    return next((count for count in (4, 2) if longest <= CONTENT_WIDTH / count), 1)


def arrange_questions(canvas: Canvas, variant: Variant) -> list[_Text]:
    """Chia trang, không cắt đôi câu hỏi."""
    result = []
    page, y = 0, MARGIN + TITLE_HEIGHT
    for number, item in enumerate(variant.items, start=1):
        title = f"Câu {number}. {item.question.content}"
        blocks = [(0.0, 0.0, CONTENT_WIDTH, title, True)]
        offset = canvas.text_height(title, CONTENT_WIDTH, QUESTION_SIZE, True) + OPTION_GAP
        options = [f"{x}. {text}" for x, text in zip(LETTERS, item.options, strict=True)]
        columns = _option_columns(canvas, options)
        cell = CONTENT_WIDTH / columns
        for start in range(0, len(options), columns):
            row = options[start : start + columns]
            for column, text in enumerate(row):
                blocks.append((column * cell, offset, cell, text, False))
            offset += max(canvas.text_height(t, cell, QUESTION_SIZE) for t in row) + OPTION_GAP
        if y + offset > BOTTOM:
            page, y = page + 1, MARGIN
        for x, top, block_width, text, bold in blocks:
            height = canvas.text_height(text, block_width, QUESTION_SIZE, bold) + 1
            result.append(_Text(page, MARGIN + x, y + top, block_width, height, text, bold))
        y += offset + 2.5
    return result


def _draw_paper_title(canvas: Canvas, exam: Exam, code: str, paper: Paper | None) -> None:
    half = CONTENT_WIDTH / 2
    canvas.fitted(MARGIN, MARGIN, half, 5, exam.unit.upper(), 9.5)
    date = f"Ngày {exam.exam_date:%d/%m/%Y}"
    canvas.text(MARGIN + half, MARGIN, half, 5, date, 9.5, align=RIGHT)
    canvas.text(MARGIN, MARGIN + 7, CONTENT_WIDTH, 8, "ĐỀ KIỂM TRA TRẮC NGHIỆM", 15, True, CENTER)
    canvas.fitted(MARGIN, MARGIN + 15, CONTENT_WIDTH, 6, exam.name, 11.5, align=CENTER)
    info = f"{exam.question_count} câu, thời gian làm bài {exam.minutes} phút"
    canvas.text(MARGIN, MARGIN + 21, CONTENT_WIDTH, 5, info, 9.5, align=CENTER, color=GRAY)
    top = MARGIN + 29
    canvas.box(MARGIN, top, CONTENT_WIDTH, 11, 1.5)
    canvas.line(MARGIN + 142, top, MARGIN + 142, top + 11, 0.35)
    canvas.text(MARGIN + 145, top, 14, 11, "Mã đề", 9.5, color=GRAY)
    canvas.text(MARGIN + 158, top, 18, 11, code, 15, True, CENTER)
    for x, caption, lead, value_width, value in (
        (3, "Họ và tên", 18, 61, paper.full_name if paper else "." * 40),
        (85, "Đơn vị", 13, 42, paper.unit if paper else "." * 26),
    ):
        canvas.text(MARGIN + x, top, lead, 11, caption, 9.5, color=GRAY)
        canvas.fitted(MARGIN + x + lead, top, value_width, 11, value, 11, bool(paper))


def _draw_paper_page(canvas, exam, code, texts, page, pages, paper) -> None:
    if page == 0:
        _draw_paper_title(canvas, exam, code, paper)
    for t in texts:
        if t.page == page:
            canvas.text(t.x, t.y, t.width, t.height, t.text, QUESTION_SIZE, t.bold, WRAP)
    owner = f"{paper.full_name}, " if paper else ""
    foot = f"{owner}mã đề {code}, trang {page + 1}/{pages}"
    canvas.text(MARGIN, sl.PAGE_HEIGHT - 12, CONTENT_WIDTH, 5, foot, 8.5, align=CENTER, color=GRAY)


# --- Đáp án ---


def _draw_answers(canvas: Canvas, exam: Exam, variants: Sequence[Variant]) -> None:
    title = "ĐÁP ÁN, DÀNH CHO CÁN BỘ CHẤM"
    canvas.text(MARGIN, MARGIN, CONTENT_WIDTH, 8, title, 15, True, CENTER)
    info = f"{exam.name}, ngày {exam.exam_date:%d/%m/%Y}"
    canvas.fitted(MARGIN, MARGIN + 8, CONTENT_WIDTH, 6, info, 11, align=CENTER)
    # Bảng dài hơn 30 câu thì chia hai nửa cạnh nhau.
    halves = 2 if exam.question_count > 30 else 1
    rows = -(-exam.question_count // halves)
    row_height = min(7.5, (BOTTOM - MARGIN - 26) / (rows + 1))
    cell = min(18.0, (CONTENT_WIDTH / halves - 6) / (len(variants) + 1))
    table_width = cell * (len(variants) + 1)
    left = MARGIN + (CONTENT_WIDTH - table_width * halves - 8 * (halves - 1)) / 2
    for half in range(halves):
        x0, y0 = left + half * (table_width + 8), MARGIN + 20
        numbers = range(half * rows, min((half + 1) * rows, exam.question_count))
        for column, text in enumerate(("Câu", *(v.code for v in variants))):
            canvas.text(x0 + column * cell, y0, cell, row_height, text, 10, True, CENTER)
        for row, number in enumerate(numbers, start=1):
            y = y0 + row * row_height
            canvas.line(x0, y, x0 + table_width, y, 0.2, LINE)
            answers = (v.items[number].answer for v in variants)
            for column, text in enumerate((str(number + 1), *answers)):
                x = x0 + column * cell
                canvas.text(x, y, cell, row_height, text, 10, column > 0, CENTER)
        canvas.box(x0, y0, table_width, (len(numbers) + 1) * row_height)


# --- Xuất tệp ---


def write_pdf(path: Path, title: str, pages: Callable[[Canvas], Iterable[Callable | None]]) -> None:
    """Ghi tệp tạm rồi mới thay tệp cũ, để lỗi giữa chừng không để lại tệp hỏng.

    `pages` trả về lần lượt các hàm vẽ một trang, None là trang trắng.
    """
    temporary = path.with_name(path.name + ".tmp")
    writer = QPdfWriter(str(temporary))
    writer.setResolution(DPI)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0))
    writer.setTitle(title)
    writer.setCreator(APP_NAME)
    painter = QPainter()
    if not painter.begin(writer):
        raise OSError(f"Không ghi được tệp {path.name}")
    try:
        canvas = Canvas(painter, DPI)
        for index, draw in enumerate(pages(canvas)):
            if index and not writer.newPage():
                raise OSError(f"Không ghi được tệp {path.name}")
            if draw:
                draw()
        if not painter.end():
            raise OSError(f"Không ghi được tệp {path.name}")
        del writer
        temporary.replace(path)
    finally:
        if painter.isActive():
            painter.end()
        temporary.unlink(missing_ok=True)


def sheets_pages(canvas: Canvas, exam: Exam, papers: Iterable[Paper]):
    for paper in papers:
        yield lambda p=paper: draw_sheet(canvas, exam, p)


def _question_pages(canvas, exam, code, texts, paper=None, duplex=False):
    pages = texts[-1].page + 1
    for page in range(pages):
        yield lambda n=page: _draw_paper_page(canvas, exam, code, texts, n, pages, paper)
    if duplex and pages % 2:
        yield None


def full_set_pages(canvas, exam, variants, papers, duplex: bool):
    """Mỗi người: phiếu trả lời rồi tới đề. In hai mặt thì phiếu nằm riêng một tờ."""
    texts = {v.code: arrange_questions(canvas, v) for v in variants}
    for paper in papers:
        yield lambda p=paper: draw_sheet(canvas, exam, p)
        if duplex:
            yield None
        yield from _question_pages(canvas, exam, paper.code, texts[paper.code], paper, duplex)


def variant_pages(canvas, exam, variants, duplex: bool):
    for variant in variants:
        texts = arrange_questions(canvas, variant)
        yield from _question_pages(canvas, exam, variant.code, texts, duplex=duplex)


def answer_pages(canvas, exam, variants):
    yield lambda: _draw_answers(canvas, exam, variants)


def page_image(draw: Callable[[Canvas], None], dpi: float = 96.0) -> QImage:
    """Ảnh một trang A4 để xem trước."""
    size = [round(side / 25.4 * dpi) for side in (sl.PAGE_WIDTH, sl.PAGE_HEIGHT)]
    image = QImage(*size, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    draw(Canvas(painter, dpi))
    painter.end()
    return image
