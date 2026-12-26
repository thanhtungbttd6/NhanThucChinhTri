"""Nghiệp vụ đợt kiểm tra: chia tỷ lệ, rút câu, sinh mã đề, phân mã đề cho người dự."""

import random
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

from app.core.grading import Thresholds
from app.core.questions import LETTERS, LEVELS, Question
from app.core.vietnamese import fold, normalize_text

MIN_QUESTIONS, MAX_QUESTIONS = 5, 60
MAX_VARIANTS = 8
FIRST_CODE = 101
MAX_MINUTES = 180
MAX_NAME_LENGTH = 100
DEFAULT_LEVEL_SHARES = {1: 30, 2: 50, 3: 20}

Cell = tuple[int, int]  # (id chủ đề, mức độ)


@dataclass(frozen=True)
class ExamInput:
    """Cài đặt của một đợt. Tỷ lệ tính theo phần trăm, mỗi nhóm cộng lại đúng 100."""

    name: str
    unit: str  # đơn vị tổ chức, in ở đầu đề và phiếu
    exam_date: date
    minutes: int
    question_count: int
    variant_count: int
    topic_shares: Mapping[int, int]
    level_shares: Mapping[int, int]

    def errors(self) -> list[str]:
        result = []
        if not normalize_text(self.name):
            result.append("Chưa đặt tên đợt kiểm tra")
        if not 1 <= self.minutes <= MAX_MINUTES:
            result.append(f"Thời gian làm bài từ 1 đến {MAX_MINUTES} phút")
        if not MIN_QUESTIONS <= self.question_count <= MAX_QUESTIONS:
            result.append(f"Số câu hỏi từ {MIN_QUESTIONS} đến {MAX_QUESTIONS}")
        if not 1 <= self.variant_count <= MAX_VARIANTS:
            result.append(f"Số mã đề từ 1 đến {MAX_VARIANTS}")
        return result


@dataclass(frozen=True)
class Exam:
    id: int
    uid: str  # mã ngẫu nhiên in trong QR, tránh lẫn phiếu của đợt khác
    name: str
    unit: str
    exam_date: date
    minutes: int
    question_count: int
    variant_count: int
    participant_count: int
    graded_count: int = 0
    thresholds: Thresholds = Thresholds()
    closed: bool = False  # cán bộ đã kết thúc chấm, người chưa nộp tính là vắng

    @property
    def finished(self) -> bool:
        """Đã chấm xong: đủ phiếu của mọi người, hoặc cán bộ đã kết thúc chấm."""
        return self.closed or 0 < self.participant_count <= self.graded_count


@dataclass(frozen=True)
class ExamQuestion:
    """Câu hỏi đã chép nguyên văn vào đợt kiểm tra."""

    id: int
    topic: str
    level: int
    content: str
    options: tuple[str, str, str, str]
    answer: str


@dataclass(frozen=True)
class VariantItem:
    question: ExamQuestion
    order: str  # "CADB": phương án in ở A là phương án C trong ngân hàng

    @property
    def options(self) -> tuple[str, ...]:
        return tuple(self.question.options[LETTERS.index(letter)] for letter in self.order)

    @property
    def answer(self) -> str:
        """Chữ cái đúng sau khi đảo phương án."""
        return LETTERS[self.order.index(self.question.answer)]


@dataclass(frozen=True)
class Variant:
    code: str
    items: tuple[VariantItem, ...]


@dataclass(frozen=True)
class Paper:
    """Bài của một người: tên và đơn vị chép lại lúc tạo đợt."""

    id: int
    number: int
    full_name: str
    unit: str
    code: str
    soldier_id: int | None = None


@dataclass
class Plan:
    """Số câu rút ở từng chủ đề, từng mức độ. Có `problems` thì chưa tạo đề được."""

    topics: dict[int, int] = field(default_factory=dict)
    levels: dict[int, int] = field(default_factory=dict)
    cells: dict[Cell, int] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)


def split_by_share(total: int, shares: Mapping[int, int]) -> dict[int, int]:
    """Chia số câu theo phần trăm, phần dư cho mục có số lẻ lớn nhất."""
    result = {key: total * share // 100 for key, share in shares.items()}
    order = sorted(shares, key=lambda key: -(total * shares[key] % 100))
    for key in order[: total - sum(result.values())]:
        result[key] += 1
    return result


def even_shares(keys: Sequence[int]) -> dict[int, int]:
    """Phần trăm chia đều, cộng lại đúng 100."""
    if not keys:
        return {}
    base, extra = divmod(100, len(keys))
    return {key: base + (index < extra) for index, key in enumerate(keys)}


def rebalance(weights: Mapping[int, int]) -> dict[int, int]:
    """Đổi các trọng số bất kỳ thành phần trăm cộng lại đúng 100, giữ nguyên tương quan."""
    total = sum(weights.values())
    if not total:
        return even_shares(list(weights))
    result = {key: 100 * weight // total for key, weight in weights.items()}
    order = sorted(weights, key=lambda key: -(100 * weights[key] % total))
    for key in order[: 100 - sum(result.values())]:
        result[key] += 1
    return result


def count_stock(questions: Iterable[Question]) -> Counter[Cell]:
    """Số câu đã duyệt theo chủ đề và mức độ."""
    return Counter((q.topic_id, q.level) for q in questions if q.approved)


def make_plan(
    total: int,
    topic_shares: Mapping[int, int],
    level_shares: Mapping[int, int],
    stock: Mapping[Cell, int],
    topic_names: Mapping[int, str],
) -> Plan:
    plan = Plan()
    for name, shares in (("chủ đề", topic_shares), ("mức độ", level_shares)):
        if sum(shares.values()) != 100:
            plan.problems.append(
                f"Tổng tỷ lệ {name} đang là {sum(shares.values())}%, cần đúng 100%"
            )
    if plan.problems:
        return plan
    plan.topics = split_by_share(total, topic_shares)
    plan.levels = split_by_share(total, level_shares)
    for topic, need in plan.topics.items():
        have = sum(stock.get((topic, level), 0) for level in plan.levels)
        if need > have:
            plan.problems.append(
                f"{topic_names[topic]} cần {need} câu nhưng chỉ có {have} câu đã duyệt"
            )
    chosen = [topic for topic, need in plan.topics.items() if need]
    for level, need in plan.levels.items():
        have = sum(stock.get((topic, level), 0) for topic in chosen)
        if need > have:
            plan.problems.append(
                f"Mức {LEVELS[level]} cần {need} câu nhưng các chủ đề đã chọn chỉ có {have} câu"
            )
    if plan.problems:
        return plan
    plan.cells = _fill_cells(plan.topics, plan.levels, stock)
    if sum(plan.cells.values()) < total:
        plan.problems.append(
            "Không ghép được đủ câu cho cả hai tỷ lệ. Hãy giảm mức độ hoặc chủ đề có ít câu"
        )
    return plan


def _fill_cells(
    topics: Mapping[int, int], levels: Mapping[int, int], stock: Mapping[Cell, int]
) -> dict[Cell, int]:
    """Xếp câu vào bảng chủ đề × mức độ sao cho khớp cả tổng hàng và tổng cột.

    Bắt đầu gần với tỷ lệ chung, sau đó tăng dần theo đường mở (bài toán luồng cực đại).
    """
    total = sum(topics.values())
    cells = {
        (t, v): min(topics[t] * levels[v] // total, stock.get((t, v), 0))
        for t in topics
        for v in levels
    }
    while True:
        rows = {t: topics[t] - sum(cells[t, v] for v in levels) for t in topics}
        columns = {v: levels[v] - sum(cells[t, v] for t in topics) for v in levels}
        # Tìm đường từ một chủ đề còn thiếu tới một mức độ còn thiếu.
        paths = [[t] for t in sorted(topics, key=lambda t: -rows[t]) if rows[t] > 0]
        seen = {("t", path[0]) for path in paths}
        found = None
        while paths and not found:
            path = paths.pop(0)
            topic = path[-1]
            for level in sorted(levels, key=lambda v: -columns[v]):
                if ("v", level) in seen or cells[topic, level] >= stock.get((topic, level), 0):
                    continue
                seen.add(("v", level))
                if columns[level] > 0:
                    found = [*path, level]
                    break
                for other in topics:
                    if ("t", other) not in seen and cells[other, level] > 0:
                        seen.add(("t", other))
                        paths.append([*path, level, other])
        if not found:
            return cells
        for index in range(0, len(found) - 1, 2):
            cells[found[index], found[index + 1]] += 1
            if index + 2 < len(found):
                cells[found[index + 2], found[index + 1]] -= 1


def draw_questions(questions: Iterable[Question], plan: Plan, rng: random.Random) -> list[Question]:
    """Rút ngẫu nhiên các câu đã duyệt đúng theo bảng phân bổ."""
    if plan.problems:
        raise ValueError(plan.problems[0])
    pool = defaultdict(list)
    for question in questions:
        if question.approved:
            pool[question.topic_id, question.level].append(question)
    return [q for cell, count in plan.cells.items() for q in rng.sample(pool[cell], count)]


def keeps_option_order(options: Iterable[str]) -> bool:
    """Phương án kiểu "Tất cả đều đúng", "Cả A và B" phải giữ nguyên vị trí."""
    pattern = r"\b(ca|tat ca)\b.*\b(tren|deu|dung|sai|phuong an)\b|\b[abcd] va [abcd]\b"
    return any(re.search(pattern, fold(text)) for text in options)


def shuffle_variant(
    questions: Sequence[ExamQuestion], rng: random.Random
) -> list[tuple[ExamQuestion, str]]:
    """Đảo thứ tự câu và phương án cho một mã đề."""
    result = []
    for question in rng.sample(questions, len(questions)):
        order = LETTERS
        if not keeps_option_order(question.options):
            order = "".join(rng.sample(LETTERS, len(LETTERS)))
        result.append((question, order))
    return result


def variant_codes(count: int) -> list[str]:
    return [str(FIRST_CODE + index) for index in range(count)]


def assign_codes(count: int, codes: Sequence[str]) -> list[str]:
    """Phát mã đề lần lượt theo danh sách, hai người liền nhau khác mã."""
    return [codes[index % len(codes)] for index in range(count)]


def sheet_code(uid: str, number: int) -> str:
    return f"{uid}-{number:03d}"
