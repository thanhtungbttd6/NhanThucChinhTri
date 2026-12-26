"""Nghiệp vụ thống kê: tỷ lệ đạt, so sánh đơn vị, câu hay sai, lịch sử từng người."""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from app.core.exams import Exam, ExamQuestion, Variant
from app.core.grading import (
    ABSENT,
    BLANK,
    DONE,
    FAILED,
    GRADES,
    MULTIPLE,
    REVIEW,
    Result,
    Thresholds,
    grade_counts,
)
from app.core.questions import LETTERS
from app.core.vietnamese import name_key, text_key


def format_percent(value: Fraction | None) -> str:
    """Một chữ số thập phân, bỏ số 0 thừa: "66,7%". Chưa có dữ liệu thì để gạch ngang."""
    if value is None:
        return "–"
    number = Decimal(value.numerator * 100) / Decimal(value.denominator)
    text = f"{number.quantize(Decimal('0.1'), ROUND_HALF_UP)}".removesuffix(".0")
    return text.replace(".", ",") + "%"


@dataclass(frozen=True)
class Summary:
    """Kết quả của một nhóm người. Điểm và xếp loại chỉ tính phiếu đã chấm xong."""

    participants: int
    absent: int
    review: int
    grades: dict[str, int]
    average: Fraction | None

    @property
    def done(self) -> int:
        return sum(self.grades.values())

    @property
    def passed(self) -> int:
        return self.done - self.grades[FAILED]

    @property
    def pass_rate(self) -> Fraction | None:
        """Số người đạt chia số người đã thi, không tính người vắng."""
        return Fraction(self.passed, self.done) if self.done else None


def summarize(results: Sequence[Result], thresholds: Thresholds) -> Summary:
    statuses = Counter(r.status for r in results)
    scores = [r.score for r in results if r.status == DONE]
    return Summary(
        len(results),
        statuses[ABSENT],
        statuses[REVIEW],
        dict(grade_counts(results, thresholds)),
        sum(scores, Fraction()) / len(scores) if scores else None,
    )


def summarize_units(results: Iterable[Result], thresholds: Thresholds) -> list[tuple[str, Summary]]:
    groups = defaultdict(list)
    for result in results:
        groups[result.unit].append(result)
    return [(unit, summarize(groups[unit], thresholds)) for unit in sorted(groups, key=text_key)]


# --- Câu hỏi ---


@dataclass(frozen=True)
class QuestionStat:
    """Số người chọn từng phương án, theo thứ tự phương án gốc trong ngân hàng."""

    question: ExamQuestion
    choices: Counter[str] = field(default_factory=Counter)

    @property
    def id(self) -> int:
        return self.question.id

    @property
    def total(self) -> int:
        return sum(self.choices.values())

    @property
    def correct(self) -> int:
        return self.choices[self.question.answer]

    @property
    def rate(self) -> Fraction | None:
        return Fraction(self.correct, self.total) if self.total else None


def tally_questions(variants: Iterable[Variant], results: Iterable[Result]) -> list[QuestionStat]:
    """Đếm lựa chọn của từng câu, quy các mã đề về cùng thứ tự phương án gốc."""
    variants = {variant.code: variant for variant in variants}
    stats: dict[int, QuestionStat] = {}
    for variant in variants.values():
        for item in variant.items:
            stats.setdefault(item.question.id, QuestionStat(item.question))
    for result in results:
        if result.status != DONE:
            continue
        for item, answer in zip(variants[result.code].items, result.answers, strict=True):
            if answer not in (BLANK, MULTIPLE):
                answer = item.order[LETTERS.index(answer)]
            stats[item.question.id].choices[answer] += 1
    return list(stats.values())


def correct_rates(
    stats: Iterable[QuestionStat], key: Callable[[ExamQuestion], object]
) -> dict[object, tuple[int, int]]:
    """Số lượt đúng và tổng số lượt trả lời theo chủ đề hoặc mức độ."""
    totals: dict[object, tuple[int, int]] = {}
    for stat in stats:
        name = key(stat.question)
        correct, total = totals.get(name, (0, 0))
        totals[name] = (correct + stat.correct, total + stat.total)
    return totals


# --- Từng người ---


@dataclass(frozen=True)
class Attempt:
    """Một người trong một đợt. `soldier_id` là None khi hồ sơ đã bị xóa."""

    soldier_id: int | None
    exam: Exam
    result: Result

    @property
    def id(self) -> int:
        return self.result.id

    @property
    def grade(self) -> str:
        return self.exam.thresholds.grade(self.result.score)


@dataclass(frozen=True)
class Person:
    """Các đợt của một người, từ cũ đến mới. Tên và đơn vị lấy ở đợt mới nhất."""

    id: int
    attempts: tuple[Attempt, ...]

    @property
    def full_name(self) -> str:
        return self.attempts[-1].result.full_name

    @property
    def unit(self) -> str:
        return self.attempts[-1].result.unit

    @property
    def done(self) -> list[Attempt]:
        return [a for a in self.attempts if a.result.status == DONE]

    @property
    def latest(self) -> Attempt | None:
        return self.done[-1] if self.done else None

    @property
    def average(self) -> Fraction | None:
        scores = [a.result.score for a in self.done]
        return sum(scores, Fraction()) / len(scores) if scores else None

    @property
    def failed(self) -> int:
        return sum(a.grade == FAILED for a in self.done)


def group_people(attempts: Iterable[Attempt]) -> list[Person]:
    groups = defaultdict(list)
    for attempt in attempts:
        if attempt.soldier_id is not None:
            groups[attempt.soldier_id].append(attempt)
    people = [
        Person(key, tuple(sorted(group, key=lambda a: (a.exam.exam_date, a.exam.id))))
        for key, group in groups.items()
    ]
    return sorted(people, key=lambda p: name_key(p.full_name))


def summarize_people(people: Iterable[Person], thresholds: Thresholds) -> Summary:
    """Mức độ nhận thức chung: mỗi người một mức theo điểm trung bình các đợt đã thi."""
    averages = [person.average for person in people]
    scores = [average for average in averages if average is not None]
    grades = Counter(thresholds.grade(score) for score in scores)
    return Summary(
        len(averages),
        len(averages) - len(scores),
        0,
        {grade: grades[grade] for grade in GRADES},
        sum(scores, Fraction()) / len(scores) if scores else None,
    )


def summarize_people_units(
    people: Iterable[Person], thresholds: Thresholds
) -> list[tuple[str, Summary]]:
    groups = defaultdict(list)
    for person in people:
        groups[person.unit].append(person)
    return [
        (unit, summarize_people(groups[unit], thresholds)) for unit in sorted(groups, key=text_key)
    ]


# --- Xếp hạng ---


@dataclass(frozen=True)
class Ranked[T: (Attempt, Person)]:
    place: int
    item: T

    @property
    def id(self) -> int:
        return self.item.id


def _rank[T: (Attempt, Person)](items: Iterable[T], score, name) -> list[Ranked[T]]:
    """Điểm cao xếp trước. Bằng điểm thì cùng hạng, người sau bỏ qua số hạng: 1, 2, 2, 4."""
    ordered = sorted(items, key=lambda item: (-score(item), name(item)))
    ranked: list[Ranked[T]] = []
    for position, item in enumerate(ordered, start=1):
        same = ranked and score(ranked[-1].item) == score(item)
        ranked.append(Ranked(ranked[-1].place if same else position, item))
    return ranked


def rank_exam(attempts: Iterable[Attempt]) -> list[Ranked[Attempt]]:
    """Xếp hạng một đợt, chỉ tính phiếu đã duyệt."""
    done = [a for a in attempts if a.result.status == DONE]
    return _rank(done, lambda a: a.result.score, lambda a: name_key(a.result.full_name))


def rank_people(people: Iterable[Person]) -> list[Ranked[Person]]:
    """Xếp hạng chung theo điểm trung bình các đợt đã thi."""
    done = [p for p in people if p.done]
    return _rank(done, lambda p: p.average, lambda p: name_key(p.full_name))
