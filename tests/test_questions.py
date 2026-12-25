from collections import Counter
from dataclasses import replace

import pytest
from openpyxl import load_workbook

from app.core.questions import (
    APPROVED,
    DRAFT,
    LEVELS,
    QuestionFilter,
    QuestionInput,
    content_key,
    filter_questions,
    parse_level,
    sort_questions,
)
from app.data.database import Database
from app.data.question_repository import QuestionRepository
from app.importers.question_excel import read_questions, sample_questions, write_template

ITEM = QuestionInput.clean(
    topic="Quân khu 3",
    level=1,
    content="Câu hỏi giả số một?",
    option_a="Một",
    option_b="Hai",
    option_c="Ba",
    option_d="Bốn",
    answer="b",
)


@pytest.fixture
def repo(tmp_path):
    database = Database(tmp_path / "t.db")
    yield QuestionRepository(database)
    database.close()


def test_samples_are_complete(repo):
    samples = sample_questions()
    assert len(samples) == 300
    assert not [item.errors() for item in samples if item.errors()]
    assert len({content_key(item.content) for item in samples}) == 300
    assert all(item.source and item.explanation for item in samples)
    assert {item.topic for item in samples} == {topic.name for topic in repo.topics()}
    assert {item.level for item in samples} == set(LEVELS)
    # Đáp án đúng rải đều để không đoán được theo chữ cái.
    assert set(Counter(item.answer for item in samples).values()) == {75}


def test_loading_samples_twice_adds_nothing(repo):
    assert repo.add_missing(sample_questions()) == 300
    assert repo.add_missing(sample_questions()) == 0
    assert not any(question.approved for question in repo.questions())


def test_validation():
    assert not ITEM.errors() and ITEM.answer == "B"
    assert replace(ITEM, option_c=" Một").errors() or replace(ITEM, option_c="Một").errors()
    for name, value in (("answer", "E"), ("level", 0), ("content", ""), ("option_d", "")):
        assert replace(ITEM, **{name: value}).errors()
    assert [parse_level(v) for v in ("Vận dụng", "thong hieu", 1, "Khó")] == [3, 2, 1, 0]


def test_filter_and_sort(repo):
    repo.add(ITEM, APPROVED)
    repo.add(replace(ITEM, content="An toàn giao thông?", level=3, topic="Chủ đề mới"))
    questions = repo.questions()

    def found(**criteria):
        return [q.id for q in filter_questions(questions, QuestionFilter(**criteria))]

    assert found() == [1, 2]
    assert found(keyword="an toan giao") == [2]
    assert found(keyword="giao an") == []
    assert found(keyword="toàn giao") == [2]
    assert found(keyword="toán giao") == []
    assert found(keyword="Bốn", level=1) == [1]
    assert found(status=DRAFT) == [2]
    assert found(topic_id=questions[1].topic_id) == [2]
    assert [q.id for q in sort_questions(questions, "content")] == [2, 1]
    assert [q.id for q in sort_questions(questions, "level", True)] == [2, 1]


def test_update_status_and_delete(repo):
    question_id = repo.add(ITEM)
    repo.update(question_id, replace(ITEM, content="Đã sửa?"), APPROVED)
    assert (repo.questions()[0].content, repo.questions()[0].approved) == ("Đã sửa?", True)
    repo.set_status([question_id], DRAFT)
    assert not repo.questions()[0].approved
    repo.delete([question_id])
    assert repo.count() == 0


def test_invalid_batch_is_not_written(repo):
    with pytest.raises(ValueError):
        repo.add_many([ITEM, replace(ITEM, answer="")])
    assert repo.count() == 0


def test_topics(repo):
    repo.add(ITEM)
    used = next(t for t in repo.topics() if t.question_count)
    with pytest.raises(ValueError, match="còn câu hỏi"):
        repo.delete_topic(used.id)
    with pytest.raises(ValueError, match="đã có"):
        repo.save_topic("quân khu 3")
    repo.save_topic("Quân khu Ba", used.id)
    assert repo.questions()[0].topic == "Quân khu Ba"


def test_excel_import(repo, tmp_path):
    path = tmp_path / "Câu hỏi.xlsx"
    write_template(path, [topic.name for topic in repo.topics()])
    book = load_workbook(path)
    lines = (
        ("Quân khu 3", "Nhận biết", "Câu mới?", "1", "2", "3", "4", "a"),
        ("Chủ đề lạ", "Vận dụng", "Câu khác?", 1945, 1946, 1947, 1948, "D"),
        ("Quân khu 3", "Nhận biết", "câu  MỚI", "1", "2", "3", "4", "A"),
        ("Quân khu 3", "Nhận biết", "Thiếu đáp án?", "1", "2", "3", "4", None),
        ("Quân khu 3", "Nhận biết", ITEM.content, "1", "2", "3", "4", "A"),
    )
    for row, line in enumerate(lines, start=5):
        for column, value in enumerate(line, start=2):
            book.worksheets[0].cell(row, column, value)
    book.save(path)
    rows = read_questions(path, [t.name for t in repo.topics()], [ITEM.content])
    assert [bool(row.errors) for row in rows] == [False, False, True, True, True]
    assert rows[1].warnings and rows[1].data.option_a == "1945"
    assert repo.add_many(row.data for row in rows if not row.errors) == 2
    assert [q.answer for q in repo.questions()] == ["A", "D"]
