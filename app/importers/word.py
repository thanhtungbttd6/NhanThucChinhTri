"""Đọc chữ trong tệp Word: .docx (và .docm) là XML nén, .doc là định dạng nhị phân Word 97–2003.

Không cần máy có cài Word. Tệp .doc chỉ đọc được phần chữ gõ, không đọc được số thứ tự tự động.
"""

import struct
import zipfile
import zlib
from collections import defaultdict
from collections.abc import Iterator, Sequence
from pathlib import Path
from xml.etree import ElementTree

from app.core.lecture import Line
from app.core.vietnamese import normalize_text

DAMAGED = "Tệp Word bị hỏng hoặc có mật khẩu."
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_SAVED_PAGE = "\f"  # chỗ sang trang Word ghi lại lúc lưu lần cuối
_SKIPPED = {
    _W + "moveFrom",  # chữ đã chuyển đi nơi khác khi theo dõi thay đổi
    "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback",
}


def read_word(path: Path) -> tuple[list[Line], bool]:
    """Trả về (các đoạn, có số trang không). Không có số trang thì `Line.page` là số đoạn."""
    data = Path(path).read_bytes()
    paged = False
    try:
        if data[:2] == b"PK":
            rows, paged = _read_docx(path)
        elif data[:8] == _OLE:
            rows = [(text, 0) for text in _read_doc(data)]
        else:
            raise ValueError(
                "Đây không phải tệp Word thật. Hãy mở bằng Word, chọn Lưu thành và lưu dạng .docx."
            )
    except (
        zipfile.BadZipFile,
        zlib.error,
        KeyError,
        ElementTree.ParseError,
        struct.error,
        IndexError,
        RuntimeError,  # tệp nén có mật khẩu
    ) as error:
        raise ValueError(DAMAGED) from error
    lines = [(normalize_text(text), page) for text, page in rows]
    lines = [(text, page) for text, page in lines if text]
    return [
        Line(text, page if paged else number, whole=True)
        for number, (text, page) in enumerate(lines, start=1)
    ], paged


# --- .docx ---


def _read_docx(path: Path) -> tuple[list[tuple[str, int]], bool]:
    with zipfile.ZipFile(path) as archive:
        body = ElementTree.fromstring(archive.read("word/document.xml")).find(_W + "body")
        numbering = _Numbering(*(_part(archive, name) for name in ("numbering", "styles")))
    if body is None:
        raise ValueError(DAMAGED)
    reader = _DocxReader(numbering)
    reader.read_blocks(body)
    return reader.rows, reader.saved_pages


def _part(archive: zipfile.ZipFile, name: str) -> ElementTree.Element | None:
    try:
        return ElementTree.fromstring(archive.read(f"word/{name}.xml"))
    except KeyError:
        return None


class _DocxReader:
    def __init__(self, numbering: "_Numbering"):
        self._numbering = numbering
        self.rows: list[tuple[str, int]] = []
        self.page = 1
        self.saved_pages = False  # Word có ghi chỗ ngắt trang lúc lưu lần cuối

    def read_blocks(self, parent) -> None:
        for block in parent:
            if block.tag in _SKIPPED:
                continue
            if block.tag == _W + "p":
                self._read_paragraph(block)
            elif block.tag == _W + "tbl":
                self._read_table(block)
            else:
                self.read_blocks(block)

    def _read_paragraph(self, paragraph) -> None:
        prefix = self._numbering.prefix(paragraph)
        first, text, boxes = None, "", []
        for piece in _pieces(paragraph, boxes):
            if piece == _SAVED_PAGE:
                self.page += 1
                self.saved_pages = True
                continue
            if first is None and piece.strip():
                first = self.page
            text += piece
        for row in (prefix + text if text.strip() else "").split("\n"):
            self.rows.append((row, first or self.page))
        for box in boxes:
            self.read_blocks(box)

    def _read_table(self, table) -> None:
        cells = [row.findall(_W + "tc") for row in table.iter(_W + "tr")]
        short = [["".join(_pieces(cell, [])).strip(" \f\n") for cell in row] for row in cells]
        key = _answer_rows(short)
        if key:
            self.rows.append((key, self.page))
            return
        for row in table.findall(_W + "tr"):
            self.read_blocks(row)


def _pieces(element, boxes: list) -> Iterator[str]:
    """Các mẩu chữ theo thứ tự. Hộp chữ được gom vào `boxes` để đọc sau."""
    for node in element:
        name = node.tag.removeprefix(_W)
        if node.tag in _SKIPPED or name in ("pPr", "rPr", "del"):
            continue
        if name == "txbxContent":
            boxes.append(node)
        elif name == "t":
            yield node.text or ""
        elif name in ("tab", "ptab"):
            yield " "
        elif name in ("br", "cr"):
            yield "\n"
        elif name == "lastRenderedPageBreak":
            yield _SAVED_PAGE
        elif name == "noBreakHyphen":
            yield "-"
        else:
            yield from _pieces(node, boxes)


def _answer_rows(rows: Sequence[Sequence[str]]) -> str:
    """Bảng đáp án xếp ngang: một hàng số câu, hàng dưới là chữ cái."""
    pairs = []
    for upper, lower in zip(rows, rows[1:], strict=False):
        pairs += [
            f"{number.removesuffix('.')}-{letter.upper()}"
            for number, letter in zip(upper, lower, strict=False)
            if number.removesuffix(".").isdecimal() and letter.upper() in ("A", "B", "C", "D")
        ]
    return "  ".join(pairs) if len(pairs) >= 3 else ""


class _Numbering:
    """Tính lại số thứ tự tự động của Word ("Câu 1.", "A."), vì tệp không lưu sẵn các số này."""

    def __init__(self, numbering, styles):
        self._levels: dict[str, dict[int, tuple[str, str, int]]] = {}
        self._abstract: dict[str, str] = {}
        self._overrides: dict[str, dict[int, int]] = {}
        self._styles: dict[str, tuple[str | None, int | None, str | None]] = {}
        self._counts: dict[str, dict[int, int]] = defaultdict(dict)
        self._started: set[str] = set()
        for item in numbering if numbering is not None else ():
            if item.tag == _W + "abstractNum":
                levels = {int(v.get(_W + "ilvl")): _level(v) for v in item.findall(_W + "lvl")}
                self._levels[item.get(_W + "abstractNumId")] = levels
            elif item.tag == _W + "num":
                name = item.get(_W + "numId")
                self._abstract[name] = _value(item, "abstractNumId", "")
                self._overrides[name] = {
                    int(v.get(_W + "ilvl")): int(_value(v, "startOverride", "1"))
                    for v in item.findall(_W + "lvlOverride")
                    if v.find(_W + "startOverride") is not None
                }
        for style in styles.findall(_W + "style") if styles is not None else ():
            number, level = _numbered(style.find(_W + "pPr"))
            name = style.get(_W + "styleId")
            self._styles[name] = (number, level, _value(style, "basedOn", None))

    def _find(self, paragraph) -> tuple[str | None, int]:
        properties = paragraph.find(_W + "pPr")
        number, level = _numbered(properties)
        style = _value(properties, "pStyle", None)
        seen = set()
        while number is None and style in self._styles and style not in seen:
            seen.add(style)
            number, inherited, style = self._styles[style]
            level = inherited if level is None else level
        return number, level or 0

    def prefix(self, paragraph) -> str:
        number, level = self._find(paragraph)
        abstract = self._abstract.get(number, "")
        levels = self._levels.get(abstract, {})
        if level not in levels:
            return ""
        counts = self._counts[abstract]
        if number not in self._started:
            self._started.add(number)
            for changed, start in self._overrides.get(number, {}).items():
                counts[changed] = start - 1
        counts[level] = counts.get(level, levels[level][2] - 1) + 1
        for deeper in [n for n in counts if n > level]:
            del counts[deeper]
        kind, text, _ = levels[level]
        if kind == "bullet":
            return "- "
        if kind == "none" or not text:
            return ""
        for n, (shape, _, start) in levels.items():
            text = text.replace(f"%{n + 1}", _format_number(counts.get(n, start), shape))
        return f"{text} "


def _value(parent, name: str, default):
    node = parent.find(_W + name) if parent is not None else None
    return node.get(_W + "val") if node is not None else default


def _numbered(properties) -> tuple[str | None, int | None]:
    node = properties.find(_W + "numPr") if properties is not None else None
    if node is None:
        return None, None
    level = _value(node, "ilvl", None)
    return _value(node, "numId", None), None if level is None else int(level)


def _level(node) -> tuple[str, str, int]:
    """(kiểu số, mẫu chữ, số bắt đầu)."""
    return (
        _value(node, "numFmt", "decimal"),
        _value(node, "lvlText", ""),
        int(_value(node, "start", "1")),
    )


def _format_number(value: int, shape: str) -> str:
    if shape in ("upperLetter", "lowerLetter") and value > 0:
        letters = chr(65 + (value - 1) % 26) * ((value - 1) // 26 + 1)
        return letters if shape == "upperLetter" else letters.lower()
    if shape in ("upperRoman", "lowerRoman"):
        text, marks = "", ((10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"))
        for amount, mark in marks:
            text += mark * (value // amount)
            value %= amount
        return text if shape == "upperRoman" else text.lower()
    return f"{value:02d}" if shape == "decimalZero" else str(value)


# --- .doc ---


def _read_doc(data: bytes) -> list[str]:
    """Lấy phần chữ chính theo bảng mảnh (piece table) của định dạng Word 97–2003."""
    streams = _open_ole(data)
    main = streams["WordDocument"]
    magic, version = struct.unpack_from("<HH", main)
    flags = struct.unpack_from("<H", main, 0x0A)[0]
    if magic != 0xA5EC or flags & 0x0100:  # bit 8: tệp có mật khẩu
        raise ValueError(DAMAGED)
    if version < 0x00C0:
        raise ValueError("Tệp Word quá cũ. Hãy mở bằng Word rồi lưu lại dạng .docx.")
    table = streams["1Table" if flags & 0x0200 else "0Table"]
    length = struct.unpack_from("<i", main, 0x4C)[0]
    start, size = struct.unpack_from("<II", main, 0x01A2)
    pieces = table[start : start + size]
    at = 0
    while pieces[at] == 1:  # bỏ qua các khối định dạng đứng trước bảng mảnh
        at += 3 + struct.unpack_from("<H", pieces, at + 1)[0]
    if pieces[at] != 2:
        raise ValueError(DAMAGED)
    size = struct.unpack_from("<I", pieces, at + 1)[0]
    pieces = pieces[at + 5 : at + 5 + size]
    count = (size - 4) // 12
    marks = struct.unpack_from(f"<{count + 1}I", pieces)
    text = ""
    for index in range(count):
        place = struct.unpack_from("<I", pieces, 4 * (count + 1) + 8 * index + 2)[0]
        long = marks[index + 1] - marks[index]
        if place & 0x40000000:  # một byte mỗi chữ
            place = (place & 0x3FFFFFFF) // 2
            text += main[place : place + long].decode("cp1252", "replace")
        else:
            text += main[place : place + 2 * long].decode("utf-16-le", "replace")
    return _split_doc_text(text[:length])


def _split_doc_text(text: str) -> list[str]:
    result, depth = [], []
    for char in text:
        if char == "\x13":  # mã trường: phần lệnh nằm trước \x14, kết quả nằm sau
            depth.append(True)
        elif char == "\x14" and depth:
            depth[-1] = False
        elif char == "\x15" and depth:
            depth.pop()
        elif not any(depth):
            result.append(char)
    table = {"\x1e": "-", "\x1f": None, "\xa0": " ", "\t": " ", "\x01": None, "\x08": None}
    plain = "".join(result).translate(str.maketrans(table))
    for mark in "\x07\x0b\x0c\x0e":  # ô bảng, xuống dòng, sang trang, sang cột
        plain = plain.replace(mark, "\r")
    return plain.split("\r")


def _open_ole(data: bytes) -> dict[str, bytes]:
    """Các luồng trong tệp OLE (Compound File Binary)."""
    sector = 1 << struct.unpack_from("<H", data, 30)[0]
    mini = 1 << struct.unpack_from("<H", data, 32)[0]
    if sector not in (512, 4096) or mini != 64:
        raise ValueError(DAMAGED)
    first_directory = struct.unpack_from("<I", data, 48)[0]
    cutoff, first_mini, _, extra, extra_count = struct.unpack_from("<5I", data, 56)

    def block(number: int) -> bytes:
        found = data[(number + 1) * sector : (number + 2) * sector]
        if not found:
            raise ValueError(DAMAGED)
        return found

    def numbers(raw: bytes) -> tuple[int, ...]:
        return struct.unpack(f"<{len(raw) // 4}I", raw[: len(raw) // 4 * 4])

    places = list(struct.unpack_from("<109I", data, 76))
    for _ in range(min(extra_count, len(data) // sector)):
        *more, extra = numbers(block(extra))
        places += more
    chain = [n for place in places if place < 0xFFFFFFFA for n in numbers(block(place))]

    def follow(start: int, links: Sequence[int], read) -> bytes:
        parts, limit = [], len(links)
        while start < 0xFFFFFFFA:
            parts.append(read(start))
            start = links[start]
            if len(parts) > limit:  # chuỗi vòng lặp
                raise ValueError(DAMAGED)
        return b"".join(parts)

    directory = follow(first_directory, chain, block)
    entries = {}
    for at in range(0, len(directory), 128):
        length = struct.unpack_from("<H", directory, at + 64)[0]
        name = directory[at : at + max(0, length - 2)].decode("utf-16-le", "replace")
        entries.setdefault(name, struct.unpack_from("<II", directory, at + 116))
    small = follow(entries["Root Entry"][0], chain, block)
    small_chain = numbers(follow(first_mini, chain, block))
    result = {}
    for name in ("WordDocument", "0Table", "1Table"):
        if name in entries:
            start, size = entries[name]
            if size < cutoff:
                raw = follow(start, small_chain, lambda n: small[n * mini : (n + 1) * mini])
            else:
                raw = follow(start, chain, block)
            result[name] = raw[:size]
    return result
