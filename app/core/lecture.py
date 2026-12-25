"""Dọn chữ đọc từ bài giảng: bỏ đầu trang và số trang, ghép dòng thành đoạn, tách câu."""

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from app.core.vietnamese import fold, normalize_text

UPPER = "A-ZÀ-ÃÈ-ÊÌÍÒ-ÕÙÚÝĂĐĨŨƠƯẠẢẤẦẨẪẬẮẰẲẴẶẸẺẼẾỀỂỄỆỈỊỌỎỐỒỔỖỘỚỜỞỠỢỤỦỨỪỬỮỰỲỴỶỸ"
EDGE_LINES = 2  # số dòng xét ở đầu và cuối mỗi trang
_PAGE_NUMBER = re.compile(r"[-–—\s]*(trang\s*)?\d{1,4}(\s*/\s*\d{1,4})?[-–—\s]*", re.IGNORECASE)
_NEW_ITEM = re.compile(
    r"([-–—+•*▪]\s|\d{1,3}([.]\d{1,2})*[.)]\s|[a-zđ]\)\s|[IVX]{1,5}[.)]\s"
    r"|(Câu|Điều|Chương|Mục|Phần|Bài)\s+([\dIVX]+)\b)",
    re.IGNORECASE,
)
_MARKER = re.compile(r"^([-–—+•*▪]|\d{1,3}([.]\d{1,2})*[.)]|[a-zđ]\)|[IVX]{1,5}[.)])\s+")
_ABBREVIATIONS = {"ts", "ths", "pgs", "gs", "tp", "tr", "st", "đ/c", "v.v", "nxb", "tw"}

# Bảng mã TCVN3 (phông .VnTime) thường gặp trong tài liệu cũ.
_TCVN3 = str.maketrans(
    "µ¸¶·¹¨»¾¼½Æ©ÇÊÈÉË®ÌÐÎÏÑªÒÕÓÔÖ×ÝØÜÞßãáâä«åèæçé¬êíëìîïóñòô­õøö÷ùúýûüþ¡¢§£¤¥¦",
    "àáảãạăằắẳẵặâầấẩẫậđèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵĂÂĐÊÔƠƯ",
)
_MODERN = re.compile(r"[ăđơưĂĐƠƯạ-ỹẠ-Ỹ]")
_TCVN3_ONLY = re.compile(r"[µ¸¶·¹¨»¾¼½©®ª«¬­§£¤¥¦]")
# Chữ "ư" của bảng mã này trùng với dấu nối mềm, bị đọc thành "-" hoặc ký tự điều khiển.
# Dấu nối thật đứng riêng, đứng sau chữ số hoặc trước chữ hoa nên được giữ lại.
_LOST_U = re.compile(
    r"[\x02\ufffe]|(?<![\d\s])-(?![\dA-Z§¡¢£¤¥¦])|(?<=\s)-(?=[^\W\dA-Z_]|[µ¸¶·¹©®«¬­])"
)


@dataclass(frozen=True)
class Line:
    text: str
    page: int  # số trang, hoặc số đoạn khi tài liệu không ghi số trang
    whole: bool = False  # đã là một đoạn trọn vẹn, không phải dòng bị ngắt


@dataclass(frozen=True)
class Sentence:
    text: str
    page: int


def decode_tcvn3(pages: Sequence[str], from_pdf: bool = True) -> tuple[list[str], bool]:
    """Đổi chữ phông .VnTime sang Unicode. Trả về (các trang, có phải đổi không)."""
    text = "".join(pages)
    old, modern = len(_TCVN3_ONLY.findall(text)), len(_MODERN.findall(text))
    letters = sum(c.isalpha() for c in text)
    if letters and old > letters * 0.03 and old > modern * 3:
        if from_pdf:
            pages = [_LOST_U.sub("\u00ad", page) for page in pages]
        return [page.translate(_TCVN3) for page in pages], True
    return list(pages), False


def looks_garbled(pages: Sequence[str]) -> bool:
    """Tài liệu dài mà gần như không có chữ tiếng Việt: phông mã cũ khác hoặc ngoại ngữ."""
    text = "".join(pages)
    letters = sum(c.isalpha() for c in text)
    return letters > 200 and len(_MODERN.findall(text)) < letters * 0.03


def _edge_key(text: str) -> str:
    return re.sub(r"\d+", "#", fold(text))


def clean_lines(pages: Sequence[str]) -> list[Line]:
    """Các dòng có nội dung. Dòng lặp lại ở mép nhiều trang là đầu trang, chân trang."""
    pages = [re.sub(r"[\x02\ufffe]", "-", page) for page in pages]  # dấu nối ở cuối dòng
    split = [[t for raw in page.splitlines() if (t := normalize_text(raw))] for page in pages]
    counts = Counter()
    for lines in split:
        edges = lines[:EDGE_LINES] + lines[-EDGE_LINES:]
        counts.update({_edge_key(text) for text in edges})
    limit = max(3, len([lines for lines in split if lines]) * 0.4)
    result = []
    for page, lines in enumerate(split, start=1):
        for index, text in enumerate(lines):
            edge = index < EDGE_LINES or index >= len(lines) - EDGE_LINES
            if edge and (_PAGE_NUMBER.fullmatch(text) or counts[_edge_key(text)] >= limit):
                continue
            result.append(Line(text, page))
    return result


def _starts_paragraph(line: Line, before: Line, typical: int) -> bool:
    if line.whole or _NEW_ITEM.match(line.text) or line.text.isupper() or before.text.isupper():
        return True
    if before.text[-1] in '.!?:;…”"':
        return len(before.text) < typical * 0.8 or before.text[-1] == ":"
    # Dòng ngắn không có dấu kết thúc là đề mục, dòng sau viết hoa là đoạn mới.
    return len(before.text) < typical * 0.7 and re.match(rf"[{UPPER}“\"]", line.text) is not None


def paragraphs(lines: Sequence[Line]) -> list[list[Line]]:
    """Ghép các dòng bị ngắt, kể cả ngắt giữa hai trang."""
    lengths = sorted(len(line.text) for line in lines)
    typical = lengths[len(lengths) * 9 // 10] if lengths else 0
    result: list[list[Line]] = []
    for line in lines:
        if not result or _starts_paragraph(line, result[-1][-1], typical):
            result.append([line])
        else:
            result[-1].append(line)
    return result


def _split_points(text: str) -> Iterable[int]:
    for match in re.finditer(rf"[.!?…][”\"]?\s+(?=[{UPPER}“\"\d])", text):
        word = text[: match.start()].split()[-1] if text[: match.start()].split() else ""
        word = word.strip('(“"')
        short = word.casefold() in _ABBREVIATIONS or (len(word) == 1 and word.isalpha())
        if not short and not re.fullmatch(r"\d{1,2}", word):
            yield match.end()


def sentences(lines: Sequence[Line]) -> list[Sentence]:
    """Tách câu, mỗi câu nhớ trang nơi nó bắt đầu."""
    result = []
    for paragraph in paragraphs(lines):
        text, starts = "", []
        for line in paragraph:
            starts.append((len(text), line.page))
            text += line.text + " "
        begin = 0
        for end in [*_split_points(text), len(text)]:
            page = next(p for start, p in reversed(starts) if start <= begin)
            sentence = _MARKER.sub("", text[begin:end].strip())
            if sentence:
                result.append(Sentence(sentence, page))
            begin = end
    return result
