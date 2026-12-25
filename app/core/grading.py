"""Nghiệp vụ chấm bài: hiểu các ô đã tô, tính điểm, xếp loại."""

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from app.core.questions import LETTERS

BLANK, MULTIPLE = "-", "*"  # ký hiệu trong chuỗi bài làm, ví dụ "AC-B*"

# Tỷ lệ diện tích ô có mực: từ FILLED là đã tô, dưới FAINT là để trống, giữa hai mức là lưng chừng.
FILLED, FAINT = 0.5, 0.2

EXCELLENT, GOOD, PASSED, FAILED = "excellent", "good", "passed", "failed"
GRADES = {EXCELLENT: "Giỏi", GOOD: "Khá", PASSED: "Đạt", FAILED: "Không đạt"}

ABSENT, REVIEW, DONE = "absent", "review", "done"
RESULT_STATUSES = {ABSENT: "Chưa nộp", REVIEW: "Cần xem lại", DONE: "Đã chấm"}


@dataclass(frozen=True)
class Thresholds:
    """Điểm thấp nhất của mức giỏi, khá, đạt."""

    excellent: Fraction = Fraction(8)
    good: Fraction = Fraction(7)
    passed: Fraction = Fraction(5)

    @classmethod
    def parse(cls, text: str) -> "Thresholds":
        """Đọc dạng lưu trong dữ liệu: "8,7,5" hoặc "8.5,7,5"."""
        return cls(*(Fraction(part) for part in text.split(",")))

    def text(self) -> str:
        """Dạng lưu trong dữ liệu, đọc lại được bằng `parse`."""
        return ",".join(str(value) for value in (self.excellent, self.good, self.passed))

    def errors(self) -> list[str]:
        if not 0 < self.passed < self.good < self.excellent <= 10:
            return ["Mức giỏi phải cao hơn khá, khá cao hơn đạt, đạt lớn hơn 0"]
        return []

    def grade(self, score: Fraction) -> str:
        """Xếp loại theo điểm chưa làm tròn."""
        if score >= self.excellent:
            return EXCELLENT
        if score >= self.good:
            return GOOD
        return PASSED if score >= self.passed else FAILED


@dataclass(frozen=True)
class Marks:
    """Bài làm đọc từ ảnh. `doubts` là số thứ tự các câu cán bộ cần nhìn lại."""

    answers: str
    doubts: tuple[int, ...] = ()


@dataclass(frozen=True)
class Result:
    """Một người trong đợt kiểm tra và kết quả, nếu đã có phiếu."""

    id: int  # id bài trong đợt
    number: int
    full_name: str
    unit: str
    code: str
    question_count: int
    answers: str = ""
    correct: int = 0
    doubts: tuple[int, ...] = ()
    confirmed: bool = False

    @property
    def status(self) -> str:
        if not self.answers:
            return ABSENT
        return DONE if self.confirmed else REVIEW

    @property
    def score(self) -> Fraction:
        return score(self.correct, self.question_count)


def read_marks(fill: Iterable[Sequence[float]]) -> Marks:
    """Đổi độ đen từng ô thành bài làm. Trường hợp không chắc luôn được ghi vào `doubts`."""
    answers, doubts = [], []
    for number, row in enumerate(fill, start=1):
        dark = [LETTERS[i] for i, value in enumerate(row) if value >= FILLED]
        faint = any(FAINT <= value < FILLED for value in row)
        if len(dark) > 1:
            answers.append(MULTIPLE)
            doubts.append(number)
        elif dark:
            answers.append(dark[0])
            if faint:
                doubts.append(number)
        else:
            answers.append(BLANK)
            doubts.append(number)
    return Marks("".join(answers), tuple(doubts))


def describe_doubt(answer: str) -> str:
    texts = {BLANK: "bỏ trống", MULTIPLE: "tô nhiều ô"}
    return texts.get(answer, f"đọc là {answer}, còn vết mờ ở ô khác")


def count_correct(answers: str, key: str) -> int:
    """Bỏ trống hoặc tô nhiều ô tính là sai."""
    if len(answers) != len(key):
        raise ValueError("Số câu trong bài làm không khớp với đề.")
    return sum(answer == right for answer, right in zip(answers, key, strict=True))


def score(correct: int, total: int) -> Fraction:
    return Fraction(correct * 10, total)


def format_score(value: Fraction) -> str:
    """Hai chữ số thập phân, bỏ số 0 thừa: "8,33", "7,5", "10"."""
    number = Decimal(value.numerator) / Decimal(value.denominator)
    text = f"{number.quantize(Decimal('0.01'), ROUND_HALF_UP)}"
    return text.rstrip("0").rstrip(".").replace(".", ",")


def grade_counts(results: Iterable[Result], thresholds: Thresholds) -> Mapping[str, int]:
    """Số người ở từng mức, chỉ tính phiếu đã chấm xong."""
    counts = Counter(thresholds.grade(r.score) for r in results if r.status == DONE)
    return {grade: counts[grade] for grade in GRADES}
