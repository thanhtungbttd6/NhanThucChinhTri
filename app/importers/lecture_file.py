"""Đọc bài giảng PDF hoặc Word thành các câu nháp."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pypdfium2

from app.core.drafting import PAGE, PARAGRAPH, Draft, draft_questions
from app.core.lecture import Line, clean_lines, decode_tcvn3, looks_garbled
from app.importers.word import read_word

WORD_SUFFIXES = (".docx", ".doc", ".docm")
SUFFIXES = (".pdf", *WORD_SUFFIXES)
_FEW_LETTERS = 20  # ít hơn mức này coi như trang không có chữ


@dataclass(frozen=True)
class Lecture:
    path: Path
    unit: str  # vị trí nguồn tính theo trang hay theo đoạn
    count: int  # số trang hoặc số đoạn
    empty_pages: tuple[int, ...]  # trang chỉ có ảnh, không đọc được chữ
    converted: bool  # đã đổi từ phông .VnTime
    drafts: tuple[Draft, ...]
    lines: tuple[Line, ...] = ()  # các đoạn của tệp Word, để xem lại chỗ lấy câu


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
    kind = path.suffix.lower()
    if kind == ".pdf":
        return _read_pdf(path, progress)
    if kind in WORD_SUFFIXES:
        return _read_word_file(path)
    raise ValueError("Chỉ nhận tệp PDF, Word (.docx, .doc).")


def _read_pdf(path: Path, progress: Callable[[int, int], bool]) -> Lecture:
    pages = read_pages(path, progress)
    empty = [n for n, text in enumerate(pages, 1) if sum(map(str.isalpha, text)) < _FEW_LETTERS]
    if pages and len(empty) == len(pages):
        raise ValueError(
            "Tệp này chỉ có ảnh quét, không có chữ để đọc. Hãy dùng tệp Word gốc nếu có."
        )
    pages, converted = _decode(pages)
    drafts = draft_questions(clean_lines(pages), path.name) if pages else []
    return Lecture(path, PAGE, len(pages), tuple(empty), converted, tuple(drafts))


def _read_word_file(path: Path) -> Lecture:
    lines, paged = read_word(path)
    if sum(c.isalpha() for line in lines for c in line.text) < _FEW_LETTERS:
        raise ValueError("Tệp Word này không có chữ để đọc, có thể chỉ gồm ảnh.")
    texts, converted = _decode([line.text for line in lines], from_pdf=False)
    lines = [replace(line, text=text) for line, text in zip(lines, texts, strict=True)]
    unit = PAGE if paged else PARAGRAPH
    drafts = draft_questions(lines, path.name, unit)
    return Lecture(path, unit, lines[-1].page, (), converted, tuple(drafts), tuple(lines))


def _decode(texts: list[str], from_pdf: bool = True) -> tuple[list[str], bool]:
    texts, converted = decode_tcvn3(texts, from_pdf)
    if looks_garbled(texts):
        raise ValueError(
            "Không đọc được tiếng Việt trong tệp này, có thể do phông chữ kiểu cũ. "
            "Hãy mở bằng Word, đổi sang phông Unicode như Times New Roman rồi lưu lại."
        )
    return texts, converted


def page_picture(path: Path, page: int, width: int) -> np.ndarray:
    """Hình một trang (đếm từ 1), ảnh màu RGB rộng `width` điểm ảnh."""
    with _open(path) as pdf:
        sheet = pdf[page - 1]
        image = sheet.render(scale=width / sheet.get_width(), rev_byteorder=True).to_numpy()
        return image[:, :, :3].copy()
