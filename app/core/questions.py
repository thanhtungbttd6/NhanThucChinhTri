"""Nghiệp vụ ngân hàng câu hỏi: kiểm tra, lọc, sắp xếp, tổng hợp."""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from app.core.vietnamese import contains_phrase, fold, normalize_text, text_key

LEVELS = {1: "Nhận biết", 2: "Thông hiểu", 3: "Vận dụng"}
DRAFT, APPROVED = "draft", "approved"
STATUSES = {DRAFT: "Chờ duyệt", APPROVED: "Đã duyệt"}
LETTERS = "ABCD"

FIELD_LABELS = {
    "topic": "Chủ đề",
    "level": "Mức độ",
    "content": "Câu hỏi",
    "option_a": "Phương án A",
    "option_b": "Phương án B",
    "option_c": "Phương án C",
    "option_d": "Phương án D",
    "answer": "Đáp án đúng",
    "explanation": "Giải thích",
    "source": "Nguồn",
    "source_url": "Liên kết nguồn",
}
OPTION_FIELDS = ("option_a", "option_b", "option_c", "option_d")
MAX_LENGTHS = {
    "topic": 100,
    "content": 600,
    **dict.fromkeys(OPTION_FIELDS, 300),
    "explanation": 1000,
    "source": 300,
    "source_url": 500,
}


@dataclass(frozen=True)
class Topic:
    id: int
    name: str
    icon: str
    question_count: int = 0


@dataclass(frozen=True)
class QuestionInput:
    """Nội dung một câu hỏi. Chủ đề ghi bằng tên."""

    topic: str
    level: int
    content: str
    option_a: str
    option_b: str
    option_c: str
    option_d: str
    answer: str
    explanation: str = ""
    source: str = ""
    source_url: str = ""

    @classmethod
    def clean(cls, **values: object) -> "QuestionInput":
        """Chuẩn hóa dữ liệu gõ tay hoặc đọc từ tệp. Mức độ sai được ghi là 0."""
        texts = {name: normalize_text(values.get(name)) for name in FIELD_LABELS}
        texts["answer"] = texts["answer"].upper().rstrip(".")
        return cls(**{**texts, "level": parse_level(texts["level"])})

    @property
    def options(self) -> tuple[str, str, str, str]:
        return self.option_a, self.option_b, self.option_c, self.option_d

    def errors(self) -> dict[str, str]:
        found = {}
        for name in ("topic", "content", *OPTION_FIELDS):
            if not getattr(self, name):
                found[name] = f"Thiếu {FIELD_LABELS[name].replace('Phương', 'phương')}"
        for name, limit in MAX_LENGTHS.items():
            if len(getattr(self, name)) > limit:
                found[name] = f"{FIELD_LABELS[name]} dài quá {limit} ký tự"
        seen: dict[str, str] = {}
        for letter, name in zip(LETTERS, OPTION_FIELDS, strict=True):
            text = getattr(self, name).casefold()
            if text and text in seen:
                found.setdefault(name, f"Phương án {letter} trùng phương án {seen[text]}")
            seen.setdefault(text, letter)
        if self.level not in LEVELS:
            found["level"] = "Mức độ phải là " + ", ".join(LEVELS.values())
        if len(self.answer) != 1 or self.answer not in LETTERS:
            found["answer"] = "Đáp án phải là A, B, C hoặc D"
        return found


@dataclass(frozen=True)
class Question(QuestionInput):
    id: int = 0
    topic_id: int = 0
    status: str = DRAFT

    @property
    def approved(self) -> bool:
        return self.status == APPROVED


@dataclass(frozen=True)
class QuestionFilter:
    keyword: str = ""
    topic_id: int | None = None
    level: int | None = None
    status: str | None = None

    @property
    def active(self) -> bool:
        return self != QuestionFilter()


def parse_level(value: object) -> int:
    text = fold(normalize_text(value))
    for number, name in LEVELS.items():
        if text in (str(number), fold(name)):
            return number
    return 0


def content_key(content: str) -> str:
    """Khóa so trùng: bỏ qua chữ hoa, dấu câu và khoảng trắng."""
    return " ".join(re.findall(r"\w+", normalize_text(content).casefold()))


def filter_questions(questions: Iterable[Question], criteria: QuestionFilter) -> list[Question]:
    """Từ khóa là một cụm từ liền nhau, tính từ đầu một từ."""
    return [
        q
        for q in questions
        if (criteria.topic_id is None or q.topic_id == criteria.topic_id)
        and (criteria.level is None or q.level == criteria.level)
        and (criteria.status is None or q.status == criteria.status)
        and (
            not criteria.keyword
            or any(
                contains_phrase(text, criteria.keyword)
                for text in (q.content, *q.options, q.source)
            )
        )
    ]


SORT_KEYS = {
    "id": lambda q: q.id,
    "content": lambda q: text_key(q.content),
    "topic": lambda q: (text_key(q.topic), q.id),
    "level": lambda q: (q.level, q.id),
    "answer": lambda q: (q.answer, q.id),
    "status": lambda q: (q.status != DRAFT, q.id),
}


def sort_questions(
    questions: Iterable[Question], field: str = "id", descending: bool = False
) -> list[Question]:
    return sorted(questions, key=SORT_KEYS[field], reverse=descending)


def level_counts(questions: Iterable[Question]) -> dict[int, int]:
    counts = Counter(q.level for q in questions)
    return {level: counts[level] for level in LEVELS}
