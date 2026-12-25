"""Chuẩn hóa, tìm kiếm và sắp xếp chữ tiếng Việt."""

import re
import unicodedata

_ALPHABET = {c: i for i, c in enumerate("0123456789aăâbcdđeêfghijklmnoôơpqrstuưvwxyz")}
# Thứ tự dấu thanh trong từ điển: ngang, huyền, hỏi, ngã, sắc, nặng.
_TONES = {"\u0300": 1, "\u0309": 2, "\u0303": 3, "\u0301": 4, "\u0323": 5}


def normalize_text(value: object) -> str:
    """Gộp khoảng trắng và đưa chữ về dạng dựng sẵn (NFC)."""
    text = "" if value is None else str(value)
    return " ".join(unicodedata.normalize("NFC", text).split())


def fold(value: str) -> str:
    """Bỏ dấu và chữ hoa để tìm kiếm: "Đặng" thành "dang"."""
    text = unicodedata.normalize("NFD", value.casefold().replace("đ", "d"))
    return "".join(c for c in text if not unicodedata.combining(c))


def contains_words(text: str, query: str) -> bool:
    """Mọi từ cần tìm đều có trong văn bản. Từ gõ có dấu thì phải khớp dấu."""
    exact, folded = normalize_text(text).casefold(), fold(text)
    return all(
        word in (folded if word == fold(word) else exact)
        for word in normalize_text(query).casefold().split()
    )


def contains_phrase(text: str, query: str) -> bool:
    """Cụm từ cần tìm nằm liền nhau trong văn bản, tính từ đầu một từ. Gõ có dấu thì khớp dấu."""
    phrase = normalize_text(query).casefold()
    source = fold(text) if phrase == fold(phrase) else normalize_text(text).casefold()
    return re.search(r"(?<!\w)" + re.escape(phrase), source) is not None


def _word_key(word: str) -> tuple:
    if word.isdecimal():
        return (-1, int(word)), ()  # "Trung đội 2" đứng trước "Trung đội 10"
    letters: list[int] = []
    tones: list[int] = []
    for char in unicodedata.normalize("NFC", word.casefold()):
        parts = unicodedata.normalize("NFD", char)
        tone = next((_TONES[c] for c in parts if c in _TONES), 0)
        base = unicodedata.normalize("NFC", "".join(c for c in parts if c not in _TONES))
        letters.append(_ALPHABET.get(base, 100 + ord(base[0])))
        tones.append(tone)
    return tuple(letters), tuple(tones)


def text_key(value: str) -> tuple:
    return tuple(_word_key(word) for word in value.split())


def name_key(full_name: str) -> tuple:
    """Xếp họ tên theo tên gọi trước, sau đó đến họ và chữ đệm."""
    words = full_name.split()
    return text_key(" ".join(words[-1:])), text_key(" ".join(words[:-1]))
