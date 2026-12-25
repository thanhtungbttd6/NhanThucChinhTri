"""Gợi ý câu hỏi trắc nghiệm từ bài giảng, chỉ dùng chữ có trong tài liệu.

Có hai nguồn: câu trắc nghiệm soạn sẵn trong tài liệu và câu ghép từ một câu văn theo quy tắc.
Mọi câu đều là bản nháp để cán bộ sửa và duyệt.
"""

import random
import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date

from app.core.lecture import UPPER, Line, Sentence, sentences
from app.core.questions import LETTERS, QuestionInput, content_key
from app.core.vietnamese import fold

EXISTING, DEFINITION, DATE, NUMBER, NAME = "existing", "definition", "date", "number", "name"
KINDS = {
    EXISTING: "Có sẵn",
    DEFINITION: "Khái niệm",
    DATE: "Thời gian",
    NUMBER: "Số liệu",
    NAME: "Tên riêng",
}
GAP = "……"
PAGE, PARAGRAPH = "trang", "đoạn"  # cách chỉ vị trí trong tài liệu nguồn
MAX_SUGGESTIONS = 150
_MIN_LENGTH, _MAX_LENGTH = 40, 380
_MAX_DEFINITION = 220


@dataclass(frozen=True)
class Draft:
    id: int
    kind: str
    page: int
    item: QuestionInput
    source_text: str = ""
    unit: str = PAGE

    @property
    def place(self) -> str:
        return f"{self.unit} {self.page}"

    @property
    def problems(self) -> list[str]:
        """Các chỗ cần sửa trước khi lưu. Chủ đề được chọn chung lúc lưu nên không tính ở đây."""
        return [text for name, text in self.item.errors().items() if name != "topic"]


# --- Câu trắc nghiệm có sẵn ---

_QUESTION = re.compile(r"(?m)^\s*(?:Câu(?:\s+hỏi)?\s*(\d{1,3})\s*[.:)]?|(\d{1,3})\s*[.)])\s+")
_OPTION = re.compile(r"(?:(?<=\s)|^)([A-Da-d])\s*[.):]\s*(?=\S)")
_ANSWER = re.compile(
    r"(?:Đáp án|Trả lời|ĐÁP ÁN|TRẢ LỜI)(?:\s+đúng)?\s*(?:là)?\s*[:.]?\s*"
    r"([A-D])\b(?!\s*[.)]?\s*\w{2})"
)
_ANSWER_LINE = re.compile(r"(?m)^\s*(?:Đáp án|Trả lời|Giải thích|ĐÁP ÁN|TRẢ LỜI|BẢNG ĐÁP ÁN)\b")
_KEY_PAIR = re.compile(r"\b(\d{1,3})\s*[-–.:)]?\s*([A-D])\b")
_HEADING = re.compile(
    rf"\n(?=(?:Chương|Phần|Bài|Mục|[IVX]+\.)\s|[{UPPER}\s\d.,:–-]{{12,}}(?:\n|$))"
)


@dataclass
class _Block:
    number: int
    start: int
    end: int
    content: str
    options: list[str]
    answer: str = ""


def _parse_block(number: int, text: str, start: int, end: int) -> _Block | None:
    """Một câu có đủ A, B, C, D theo thứ tự trong khoảng [start, end) của văn bản."""
    body = text[start:end]
    marks = []
    for match in _OPTION.finditer(body):
        if len(marks) < 4 and match.group(1).upper() == LETTERS[len(marks)]:
            marks.append(match)
    if len(marks) < 4:
        return None
    tail = body[marks[3].end() :]
    cut = min(
        (m.start() for m in (_ANSWER_LINE.search(tail), _HEADING.search(tail)) if m),
        default=len(tail),
    )
    inline = _ANSWER.search(tail)
    if inline:
        cut = min(cut, inline.start())
    stops = [m.start() for m in marks[1:]] + [marks[3].end() + cut]
    options = [body[m.end() : stop] for m, stop in zip(marks, stops, strict=True)]
    block = _Block(number, start, end, body[: marks[0].start()], options)
    block.answer = inline.group(1) if inline else ""
    block.end = start + marks[3].end() + (max(cut, inline.end()) if inline else cut)
    return block


def _answer_table(text: str) -> dict[int, str]:
    """Bảng đáp án cuối tài liệu: "1. B  2. C" hoặc "1-B, 2-C"."""
    pairs = _KEY_PAIR.findall(text)
    numbers = [int(number) for number, _ in pairs]
    if len(numbers) < 3 or len(set(numbers)) != len(numbers):
        return {}
    return {int(number): letter for number, letter in pairs}


def existing_questions(lines: Sequence[Line]) -> tuple[list[tuple[int, QuestionInput]], list[Line]]:
    """Tách các câu trắc nghiệm soạn sẵn. Trả về (trang, câu hỏi) và các dòng còn lại.

    Tài liệu không ghi đáp án thì để trống cho cán bộ chọn, không đoán.
    """
    text, offsets = "", []
    for line in lines:
        offsets.append(len(text))
        text += line.text + "\n"
    heads = list(_QUESTION.finditer(text))
    blocks: list[_Block] = []
    for index, head in enumerate(heads):
        end = heads[index + 1].start() if index + 1 < len(heads) else len(text)
        block = _parse_block(int(head.group(1) or head.group(2)), text, head.end(), end)
        if block:
            block.start = head.start()
            blocks.append(block)
    if not blocks:
        return [], list(lines)
    numbers = [block.number for block in blocks]
    if len(set(numbers)) == len(numbers):  # đánh số lại từ đầu thì không ghép bảng đáp án
        table = _answer_table(text[blocks[-1].end :])
        for block in blocks:
            block.answer = block.answer or table.get(block.number, "")
    found = []
    for block in blocks:
        page = next(
            line.page
            for line, start in zip(reversed(lines), reversed(offsets), strict=True)
            if start <= block.start
        )
        options = {f"option_{x}": t for x, t in zip("abcd", block.options, strict=True)}
        item = QuestionInput.clean(level=1, content=block.content, answer=block.answer, **options)
        found.append((page, item))
    table_start = blocks[-1].end if _answer_table(text[blocks[-1].end :]) else len(text)
    rest = [
        line
        for line, start in zip(lines, offsets, strict=True)
        if start < table_start and not any(b.start <= start < b.end for b in blocks)
    ]
    return found, rest


# --- Câu ghép từ câu văn ---

# Câu mở đầu bằng các từ này dựa vào câu trước, đứng một mình sẽ khó hiểu.
_DEPENDENT = re.compile(
    r"(đây|đó|điều này|điều đó|việc này|việc đó|vì vậy|vì thế|do đó|do vậy|bởi vậy|tuy nhiên|"
    r"ngoài ra|đồng thời|bên cạnh đó|mặt khác|song|nhưng|nó|họ|như vậy|trong đó|sau đó|từ đó|"
    r"trước đó|những điều này|các nội dung này|theo đó|cụ thể|ví dụ|ở đây|tại đây|chính vì|"
    r"hiện nay|năm nay|ông|bà)\b",
    re.IGNORECASE,
)
_ROMAN = {"I": 1, "V": 5, "X": 10}


@dataclass(frozen=True)
class _Fact:
    """Một chỗ có thể để trống trong câu văn."""

    kind: str
    group: str  # chỉ lấy phương án sai trong cùng nhóm
    start: int
    end: int
    value: str
    ask: str  # nhắc cán bộ và người thi đang hỏi loại thông tin nào
    nearby: Callable[[random.Random], Iterable[str]] = field(default=lambda rng: ())


def _usable(sentence: Sentence) -> bool:
    text = sentence.text
    return (
        _MIN_LENGTH <= len(text) <= _MAX_LENGTH
        and len(text.split()) >= 8
        and text[-1] in '.;”"'
        and re.match(rf"[{UPPER}“\"\d]", text) is not None
        and not _DEPENDENT.match(text)
        and text.count("(") == text.count(")")
        and text.count("“") == text.count("”")
    )


def _shifted(value: int, rng: random.Random, low: int, high: int, step: int = 1) -> list[int]:
    near = [value + d * step for d in range(-5, 6) if d and low <= value + d * step <= high]
    rng.shuffle(near)
    return near


_DATES = (
    ("ngày đủ", r"ngày\s+(?:mồng\s+|mùng\s+)?\d{1,2}\s+tháng\s+\d{1,2}\s+năm\s+(\d{4})"),
    ("ngày số", r"\b\d{1,2}\s*[/.-]\s*\d{1,2}\s*[/.-]\s*(\d{4})\b"),
    ("tháng năm", r"tháng\s+\d{1,2}\s*(?:năm\s+|/\s*)(\d{4})\b"),
    ("năm", r"năm\s+(\d{4})\b(?!\s*[-–]\s*\d)"),
)


def _dates(text: str) -> list[_Fact]:
    today = date.today().year
    facts: list[_Fact] = []
    for group, pattern in _DATES:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            if any(f.start < match.end() and match.start() < f.end for f in facts):
                continue
            year = int(match.group(1))
            if not 1000 <= year <= 2100:
                continue
            value, at = match.group(), match.start(1) - match.start()
            latest = max(year, today)  # không gợi ý mốc ở tương lai

            def nearby(rng, value=value, at=at, year=year, latest=latest):
                return [
                    f"{value[:at]}{y}{value[at + 4 :]}" for y in _shifted(year, rng, 1000, latest)
                ]

            facts.append(_Fact(DATE, group, match.start(), match.end(), value, "thời gian", nearby))
    return facts


_NUMBER = re.compile(
    r"(?<![\w/.,-])(\d{1,3}(?:\.\d{3})+|\d+(?:,\d+)?)(\s*%|\s+[^\W\d_]+)", re.UNICODE
)
_NOT_COUNT = re.compile(
    r"(số|điều|khoản|điểm|mục|chương|phần|bài|câu|trang|ngày|tháng|năm|khóa|lần thứ|thứ|quý|"
    r"nghị quyết|chỉ thị|nghị định|thông tư|luật|đoàn|đội|khu|quyển|tập|từ|đến|giai đoạn|"
    r"nhiệm kỳ|hội)\s*$",
    re.IGNORECASE,
)


def _numbers(text: str) -> list[_Fact]:
    facts = []
    for match in _NUMBER.finditer(text):
        raw, unit = match.group(1), match.group(2).strip()
        if _NOT_COUNT.search(text[: match.start()]) or unit in ("năm", "tháng", "và", "đến"):
            continue
        percent = unit == "%"
        number = raw.replace(".", "")
        if not percent and ("," in number or 1900 <= int(number) <= 2100 or int(number) < 2):
            continue

        def nearby(rng, number=number, raw=raw, percent=percent):
            tail = "%" if percent else ""
            if "," in number:
                whole, part = number.split(",")
                return [f"{n},{part}{tail}" for n in _shifted(int(whole), rng, 0, 100)]
            value = int(number)
            step = 1 if value < 30 else 5 if value <= 100 else 10 ** (len(number) - 2)
            high = 100 if percent else 10**9
            texts = (
                f"{n:,}".replace(",", ".") if "." in raw else str(n)
                for n in _shifted(value, rng, 2, high, step)
            )
            return [text + tail for text in texts]

        end = match.end() if percent else match.end(1)
        value = f"{raw}%" if percent else raw
        facts.append(_Fact(NUMBER, f"số {unit}", match.start(), end, value, "con số", nearby))
    return facts


def _to_roman(value: int) -> str:
    tens, ones = divmod(value, 10)
    return "X" * tens + ("", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX")[ones]


def _from_roman(text: str) -> int:
    values = [_ROMAN[c] for c in text]
    pairs = zip(values, [*values[1:], 0], strict=True)
    return sum(-a if a < b else a for a, b in pairs)


def _congresses(text: str) -> list[_Fact]:
    facts = []
    for match in re.finditer(r"(?:lần thứ|Đại hội|khóa)\s+([IVX]{1,5})\b", text):
        value = _from_roman(match.group(1))
        if _to_roman(value) != match.group(1):
            continue

        def nearby(rng, value=value):
            return [_to_roman(n) for n in _shifted(value, rng, 1, max(value + 1, 4))]

        facts.append(
            _Fact(
                NUMBER, "La Mã", match.start(1), match.end(1), match.group(1), "số thứ tự", nearby
            )
        )
    return facts


_CAPITAL = rf"[{UPPER}][^\W\d_]*"
_HEADS = (
    "Quân khu|Sư đoàn|Trung đoàn|Tiểu đoàn|Quân đoàn|Quân chủng|Binh chủng|Chiến dịch|Chiến thắng|"
    "Nghị quyết|Chỉ thị|Hiệp định|Luật|Phong trào|Cuộc vận động|Học viện|Tỉnh|Thành phố"
)
_NAMED = re.compile(
    rf"\b((?i:{_HEADS}))\s+((?:số\s+)?\d+[\w/-]*|{_CAPITAL}(?:\s+(?:-\s+)?{_CAPITAL})+|“[^”]{{3,60}}”)"
)
_PERSON = re.compile(
    r"\b(?i:đồng chí|Đại tướng|Thượng tướng|Trung tướng|Thiếu tướng|Tổng Bí thư|anh hùng|liệt sĩ|"
    rf"nhà thơ|nhạc sĩ)\s+({_CAPITAL}(?:\s+{_CAPITAL}){{1,3}})"
)
_QUOTED = re.compile(r"“([^“”]{6,90})”")


def _names(text: str) -> list[_Fact]:
    facts = []
    for match in _PERSON.finditer(text):
        facts.append(
            _Fact(NAME, "người", match.start(1), match.end(1), match.group(1), "tên người")
        )
    for match in _NAMED.finditer(text):
        head, name = match.group(1).casefold(), match.group(2)
        facts.append(_Fact(NAME, head, match.start(2), match.end(2), name, f"tên {head}"))
    for match in _QUOTED.finditer(text):
        value = match.group(1).strip(" .,;")
        size = "ngắn" if len(value.split()) <= 5 else "dài"
        facts.append(_Fact(NAME, f"trích {size}", match.start(1), match.end(1), value, "cụm từ"))
    return facts


def _cloze(sentence: Sentence, fact: _Fact) -> str:
    text = sentence.text[: fact.start] + GAP + sentence.text[fact.end :]
    return f"Chọn {fact.ask} đúng để điền vào chỗ trống: {text}"


def _comparable(fact: _Fact, value: str) -> bool:
    """Số liệu quá chênh lệch thì nhìn là biết sai, không dùng làm phương án."""
    if fact.kind != NUMBER or fact.group == "La Mã":
        return True
    right, other = _amount(fact.value), _amount(value)
    return right / 4 <= other <= right * 4


def _amount(text: str) -> float:
    return float(text.rstrip("%").replace(".", "").replace(",", "."))


def _pick_wrong(
    fact: _Fact, sentence: str, pool: Iterable[str], rng: random.Random
) -> list[str] | None:
    """Ba phương án sai cùng loại: ưu tiên giá trị khác trong tài liệu, thiếu thì lấy số lân cận."""
    known = {content_key(fact.value)}
    whole = content_key(sentence)
    others = [value for value in dict.fromkeys(pool) if _comparable(fact, value)]
    rng.shuffle(others)
    if fact.kind in (DATE, NUMBER):
        others = others[:2]  # luôn có số gần đúng để không đoán được ngay
    wrong = []
    for value in [*others, *fact.nearby(rng)]:
        key = content_key(value)
        if key in known or (fact.kind == NAME and key in whole):
            continue
        known.add(key)
        if fact.kind == DATE:  # "Tháng 8" ở đầu câu, "tháng 8" ở giữa câu
            value = value[0].upper() + value[1:] if fact.value[0].isupper() else value.lower()
        wrong.append(value)
        if len(wrong) == 3:
            return wrong
    return None


_IS = re.compile(r"^(?P<subject>[^,;:()]{4,70}?)\s+là\s+(?P<meaning>[^:]{25,})[.;]$")
_NOT_SUBJECT = re.compile(
    r"\b(không|được|bị|đã|sẽ|phải|nếu|khi|vì|để|mà|cho|rằng|coi|gọi|này|đó|ta|tức|nghĩa|chỉ|ngày|năm"
    r"|thực sự|luôn|vẫn|chính|có|tên|cần|dạy|đây|quy định)\b|\d",
    re.IGNORECASE,
)


def _definition(text: str) -> tuple[str, str] | None:
    match = _IS.match(text)
    if not match or _NOT_SUBJECT.search(match["subject"]):
        return None
    meaning = match["meaning"].strip()
    if len(meaning) > _MAX_DEFINITION or len(match["subject"].split()) < 2:
        return None
    return match["subject"], meaning[0].upper() + meaning[1:]


def _with_options(
    content: str, right: str, wrong: Sequence[str], level: int, rng: random.Random
) -> QuestionInput:
    options = [right, *wrong]
    rng.shuffle(options)
    if all(re.fullmatch(r"[\d.,]+%?", text) for text in options):
        options.sort(key=_amount)
    named = {f"option_{x}": text for x, text in zip("abcd", options, strict=True)}
    return QuestionInput.clean(
        level=level, content=content, answer=LETTERS[options.index(right)], **named
    )


def _suggest(
    rows: Sequence[Sentence], rng: random.Random
) -> list[tuple[str, Sentence, QuestionInput]]:
    first = {}
    for row in rows:
        first.setdefault(content_key(row.text), row)
    usable = [s for s in first.values() if _usable(s)]
    meanings = {s: d for s in usable if (d := _definition(s.text))}
    facts = {
        s: [*_dates(s.text), *_congresses(s.text), *_numbers(s.text), *_names(s.text)]
        for s in usable
    }
    pools = defaultdict(list)
    for found in facts.values():
        for fact in found:
            pools[fact.group].append(fact.value)
    result = []
    for sentence in usable:
        if sentence in meanings and len({subject for subject, _ in meanings.values()}) >= 4:
            subject, right = meanings[sentence]
            own = fold(subject)
            others = [
                meaning
                for other, meaning in meanings.values()
                if fold(other) not in own
                and own not in fold(other)
                and own not in fold(meaning)
                and 0.3 <= len(meaning) / len(right) <= 3
            ]
            others = list(dict.fromkeys(others))
            if len(others) >= 3:
                content = f"Theo tài liệu, nội dung nào nói về “{subject}”?"
                item = _with_options(content, right, rng.sample(others, 3), 2, rng)
                result.append((DEFINITION, sentence, item))
                continue
        for fact in facts[sentence]:
            wrong = _pick_wrong(fact, sentence.text, pools[fact.group], rng)
            left = sentence.text[: fact.start] + " " + sentence.text[fact.end :]
            if wrong and f" {content_key(fact.value)} " not in f" {content_key(left)} ":
                item = _with_options(_cloze(sentence, fact), fact.value, wrong, 1, rng)
                result.append((fact.kind, sentence, item))
                break
    return result


def _thin_out(found: list, limit: int) -> list:
    """Bớt đều trên toàn tài liệu khi có quá nhiều gợi ý."""
    if len(found) <= limit:
        return found
    return [found[index * len(found) // limit] for index in range(limit)]


def draft_questions(lines: Sequence[Line], file_name: str, unit: str = PAGE) -> list[Draft]:
    """Mọi câu nháp của một tài liệu, theo thứ tự trang. Cùng tài liệu cho cùng kết quả."""
    rng = random.Random(file_name)
    ready, rest = existing_questions(lines)
    found = [(EXISTING, page, item, "") for page, item in ready]
    suggestions = _thin_out(_suggest(sentences(rest), rng), MAX_SUGGESTIONS)
    found += [(kind, s.page, item, s.text) for kind, s, item in suggestions]
    result, seen = [], set()
    for kind, page, item, text in found:
        key = content_key(item.content)
        if key in seen:
            continue
        seen.add(key)
        item = replace(item, explanation=text[:1000], source=f"{file_name}, {unit} {page}"[-300:])
        result.append(Draft(len(result) + 1, kind, page, item, text, unit))
    return result
