import random
from collections import Counter
from dataclasses import replace
from datetime import date

import pytest

from app.core.exams import (
    ExamInput,
    assign_codes,
    count_stock,
    even_shares,
    keeps_option_order,
    make_plan,
    split_by_share,
)
from app.core.questions import APPROVED, QuestionInput
from app.core.roster import SoldierInput
from app.data.database import Database
from app.data.exam_repository import ExamRepository
from app.data.question_repository import QuestionRepository
from app.data.roster_repository import RosterRepository

NAMES = {1: "Chủ đề 1", 2: "Chủ đề 2", 3: "Chủ đề 3"}
LEVEL_SHARES = {1: 30, 2: 50, 3: 20}


@pytest.fixture
def database(tmp_path):
    database = Database(tmp_path / "t.db")
    yield database
    database.close()


@pytest.fixture
def bank(database):
    """Ba chủ đề, mỗi chủ đề 6 câu đã duyệt cho từng mức độ và một câu chờ duyệt."""
    repo = QuestionRepository(database)
    names = [topic.name for topic in repo.topics()[:3]]

    def question(topic, level, n):
        text = f"{topic} {level} {n}"
        options = {f"option_{x}": f"{text} {x}" for x in "abcd"}
        return QuestionInput(topic, level, text, **options, answer="ABCD"[n % 4])

    repo.add_many([question(t, v, n) for t in names for v in (1, 2, 3) for n in range(6)], APPROVED)
    repo.add_many([question(t, 1, 99) for t in names])
    return repo


@pytest.fixture
def soldiers(database):
    repo = RosterRepository(database)
    unit = repo.sub_units()[0]
    repo.add_many(unit.id, [SoldierInput(f"Người Giả {n}") for n in range(7)])
    return repo.soldiers()


def exam_input(bank, **changes):
    topics = [topic.id for topic in bank.topics()[:3]]
    item = ExamInput(
        "Đợt thử", "Đại đội giả", date(2026, 12, 26), 30, 20, 3, even_shares(topics), LEVEL_SHARES
    )
    return replace(item, **changes)


def test_shares_always_add_up():
    assert split_by_share(30, {1: 50, 2: 30, 3: 20}) == {1: 15, 2: 9, 3: 6}
    for total in range(5, 61):
        for size in range(1, 12):
            shares = even_shares(range(size))
            assert sum(shares.values()) == 100
            counts = split_by_share(total, shares)
            assert sum(counts.values()) == total
            assert max(counts.values()) - min(counts.values()) <= 1


def test_plan_matches_both_shares_when_possible():
    rng = random.Random(1)
    for _ in range(300):
        # Kho được dựng từ một cách chia có sẵn, nên luôn tồn tại lời giải.
        total = rng.randint(5, 60)
        topics = split_by_share(total, {1: 45, 2: 35, 3: 20})
        levels = split_by_share(total, LEVEL_SHARES)
        slots = [v for v, count in levels.items() for _ in range(count)]
        rng.shuffle(slots)
        rows = [t for t, count in topics.items() for _ in range(count)]
        stock = Counter(zip(rows, slots, strict=True))
        plan = make_plan(total, {1: 45, 2: 35, 3: 20}, LEVEL_SHARES, stock, NAMES)
        assert not plan.problems
        assert all(count <= stock[cell] for cell, count in plan.cells.items())
        for topic, need in topics.items():
            assert sum(plan.cells[topic, v] for v in levels) == need
        for level, need in levels.items():
            assert sum(plan.cells[t, level] for t in topics) == need


def test_plan_reports_problems():
    stock = {(1, 1): 30, (1, 2): 30, (2, 1): 30}

    def problems(topics, levels):
        return make_plan(10, topics, levels, stock, NAMES).problems

    assert "90%" in problems({1: 90}, {1: 100, 2: 0, 3: 0})[0]
    assert "Vận dụng" in problems({1: 100}, LEVEL_SHARES)[0]
    assert "Chủ đề 3" in problems({3: 100}, {1: 100, 2: 0, 3: 0})[0]
    assert "cả hai tỷ lệ" in problems({1: 20, 2: 80}, {1: 50, 2: 50, 3: 0})[0]
    assert not problems({1: 50, 2: 50}, {1: 60, 2: 40, 3: 0})


def test_neighbours_get_different_codes():
    codes = assign_codes(7, ["101", "102", "103"])
    assert all(a != b for a, b in zip(codes, codes[1:], strict=False))
    assert max(Counter(codes).values()) - min(Counter(codes).values()) <= 1


def test_options_referring_to_letters_keep_order():
    assert keeps_option_order(["1", "2", "3", "Tất cả đều đúng"])
    assert keeps_option_order(["1", "2", "Cả A và B", "4"])
    assert not keeps_option_order(["Cả nước", "Ca sĩ", "Đà Nẵng", "Hà Nội"])


def test_create_exam(database, bank, soldiers):
    repo = ExamRepository(database)
    exam_id = repo.create(exam_input(bank), bank.questions(), soldiers, random.Random(5))
    exam = repo.exams()[0]
    assert (exam.id, exam.question_count, exam.variant_count, exam.participant_count) == (
        exam_id,
        20,
        3,
        7,
    )
    variants = repo.variants(exam_id)
    assert [v.code for v in variants] == ["101", "102", "103"]
    contents = {frozenset(i.question.content for i in v.items) for v in variants}
    assert len(contents) == 1 and len(next(iter(contents))) == 20
    assert not any("99" in text for text in next(iter(contents)))  # câu chờ duyệt
    assert len({tuple(i.question.id for i in v.items) for v in variants}) == 3
    levels = Counter(item.question.level for item in variants[0].items)
    assert levels == split_by_share(20, LEVEL_SHARES)
    # Sau khi đảo, chữ cái đáp án vẫn chỉ đúng nội dung đáp án gốc.
    originals = {q.content: q for q in bank.questions()}
    for variant in variants:
        for item in variant.items:
            original = originals[item.question.content]
            right = original.options["ABCD".index(original.answer)]
            assert item.options["ABCD".index(item.answer)] == right
            assert sorted(item.options) == sorted(original.options)


def test_exam_keeps_its_own_copy(database, bank, soldiers):
    repo = ExamRepository(database)
    exam_id = repo.create(exam_input(bank), bank.questions(), soldiers)
    before = repo.variants(exam_id), [p.full_name for p in repo.papers(exam_id)]
    bank.delete([q.id for q in bank.questions()])
    RosterRepository(database).delete([s.id for s in soldiers])
    assert (repo.variants(exam_id), [p.full_name for p in repo.papers(exam_id)]) == before
    repo.delete([exam_id])
    for table in ("exam_questions", "exam_variants", "exam_variant_items", "exam_papers"):
        assert database.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"] == 0


def test_invalid_exam_is_not_written(database, bank, soldiers):
    repo = ExamRepository(database)
    for item, people in (
        (exam_input(bank, name=" "), soldiers),
        (exam_input(bank), []),
        (exam_input(bank, question_count=61), soldiers),
        (exam_input(bank, question_count=60), soldiers),  # vượt số câu đã duyệt
    ):
        with pytest.raises(ValueError):
            repo.create(item, bank.questions(), people)
    assert repo.count() == 0


def test_stock_counts_only_approved(bank):
    assert sum(count_stock(bank.questions()).values()) == 54
