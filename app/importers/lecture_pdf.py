"""Đọc chữ và hình từng trang của bài giảng PDF."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pypdfium2

from app.core.drafting import Draft, draft_questions
from app.core.lecture import clean_lines, decode_tcvn3, looks_garbled

_FEW_LETTERS = 20  # ít hơn mức này coi như trang không có chữ


@dataclass(frozen=True)
class Lecture:
    path: Path
    page_count: int
    empty_pages: tuple[int, ...]  # trang chỉ có ảnh, không đọc được chữ
    converted: bool  # đã đổi từ phông .VnTime
    drafts: tuple[Draft, ...]


def _open(path: Path) -> pypdfium2.PdfDocument:
    try:
        return pypdfium2.PdfDocument(Path(path).read_bytes())
    except pypdfium2.PdfiumError as error:
        raise ValueError("Tệp PDF bị hỏng hoặc có mật khẩu.") from error


def read_pages(path: Path, progress: Callable[[int, int], bool] = lambda *_: True) -> list[str]:
    """Chữ của từng trang. `progress` nhận (trang vừa đọc, tổng số), trả về False để dừng."""
    pages = []
    with _open(path) as pdf:
        total = len(pdf)
        for index in range(total):
            page = pdf[index]
            text = page.get_textpage()
            pages.append(text.get_text_range())
            text.close()
            page.close()
            if not progress(index + 1, total):
                return []
    return pages


def read_lecture(path: Path, progress: Callable[[int, int], bool] = lambda *_: True) -> Lecture:
    path = Path(path)
    if path.suffix.lower() != ".pdf":
        raise ValueError("Chỉ nhận tệp PDF. Tệp Word hãy lưu lại thành PDF trước.")
    pages = read_pages(path, progress)
    empty = [n for n, text in enumerate(pages, 1) if sum(map(str.isalpha, text)) < _FEW_LETTERS]
    if pages and len(empty) == len(pages):
        raise ValueError(
            "Tệp này chỉ có ảnh quét, không có chữ để đọc. Hãy dùng bản PDF xuất từ Word."
        )
    pages, converted = decode_tcvn3(pages)
    if looks_garbled(pages):
        raise ValueError(
            "Không đọc được tiếng Việt trong tệp này, có thể do phông chữ kiểu cũ. "
            "Hãy mở bản Word, đổi sang phông Unicode như Times New Roman rồi xuất lại PDF."
        )
    drafts = draft_questions(clean_lines(pages), path.name) if pages else []
    return Lecture(path, len(pages), tuple(empty), converted, tuple(drafts))


def page_picture(path: Path, page: int, width: int) -> np.ndarray:
    """Hình một trang (đếm từ 1), ảnh màu RGB rộng `width` điểm ảnh."""
    with _open(path) as pdf:
        sheet = pdf[page - 1]
        image = sheet.render(scale=width / sheet.get_width(), rev_byteorder=True).to_numpy()
        return image[:, :, :3].copy()
