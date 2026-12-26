import random
from dataclasses import replace
from datetime import date
from fractions import Fraction

import pytest
from openpyxl import load_workbook

from app.core.exams import Exam, ExamInput, even_shares
from app.core.grading import ABSENT, DONE, REVIEW, Result, Thresholds
from app.core.questions import APPROVED, LETTERS
from app.core.roster import SoldierInput
from app.core.statistics import (
    Attempt,
    correct_rates,
    format_percent,
    group_people,
    rank_exam,
    rank_people,
    summarize,
    summarize_people,
    summarize_units,
    tally_questions,
)
from app.data.backup import restore_backup, save_backup
from app.data.database import Database
from app.data.exam_repository import ExamRepository
from app.data.question_repository import QuestionRepository
from app.data.result_repository import ResultRepository
from app.data.roster_repository import RosterRepository
from app.exporters.report_excel import write_report
from app.importers.question_excel import sample_questions

COUNT = 10


@pytest.fixture
def database(tmp_path):
    (tmp_path / "goc").mkdir()
    database = Database(tmp_path / "goc" / "data.db")
    QuestionRepository(database).add_many(sample_questions(), APPROVED)
    roster = RosterRepository(database)
    for unit in roster.sub_units()[:2]:
        names = [SoldierInput(f"Người Giả {unit.id}{n}") for n in range(3)]
        roster.add_many(unit.id, names)
    yield database
    database.close()


def new_exam(database, day=26, name="Đợt thử"):
    questions = QuestionRepository(database)
    topics = [t.id for t in questions.topics()]
    shares = {1: 30, 2: 50, 3: 20}
    item = ExamInput(name, "", date(2026, 12, day), 45, COUNT, 2, even_shares(topics), shares)
    exams = ExamRepository(database)
    exam_id = exams.create(
        item, questions.questions(), RosterRepository(database).soldiers(), random.Random(day)
    )
    return next(e for e in exams.exams() if e.id == exam_id)


def answers_with(key, correct):
    """Đúng `correct` câu đầu, các câu sau chọn sai."""
    wrong = {letter: LETTERS[(LETTERS.index(letter) + 1) % 4] for letter in LETTERS}
    return "".join(k if i < correct else wrong[k] for i, k in enumerate(key))


def fill(database, exam, scores):
    """`scores` là số câu đúng của từng người, None là chưa nộp."""
    results = ResultRepository(database)
    for paper, correct in zip(results.results(exam.id), scores, strict=True):
        if correct is not None:
            results.save(paper.id, answers_with(results.key(paper.id), correct))
    return results


def test_summary_excludes_absent_and_unconfirmed(database):
    exam = new_exam(database)
    results = fill(database, exam, [10, 7, 4, 5, None, None])
    doubtful = results.results(exam.id)[4]
    results.save(doubtful.id, answers_with(results.key(doubtful.id), 1), [3], confirmed=False)
    rows = results.results(exam.id)
    assert [r.status for r in rows] == [DONE] * 4 + [REVIEW, ABSENT]
    total = summarize(rows, exam.thresholds)
    assert (total.participants, total.done, total.absent, total.review) == (6, 4, 1, 1)
    assert total.grades == {"excellent": 1, "good": 1, "passed": 1, "failed": 1}
    assert total.pass_rate == Fraction(3, 4)
    assert total.average == Fraction(26, 4)
    units = summarize_units(rows, exam.thresholds)
    assert [name for name, _ in units] == ["Trung đội 1", "Trung đội 2"]
    assert [s.pass_rate for _, s in units] == [Fraction(2, 3), 1]


def test_no_results_has_no_rate(database):
    exam = new_exam(database)
    total = summarize(ResultRepository(database).results(exam.id), exam.thresholds)
    assert total.pass_rate is None and total.average is None
    assert format_percent(total.pass_rate) == "–"


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (Fraction(2, 3), "66,7%"),
        (Fraction(1), "100%"),
        (Fraction(0), "0%"),
        (Fraction(1, 2), "50%"),
    ],
)
def test_format_percent(value, text):
    assert format_percent(value) == text


def test_question_tally_undoes_shuffling(database):
    """Mọi người cùng chọn một nội dung thì phải cộng vào cùng một phương án gốc."""
    exam = new_exam(database)
    results = ResultRepository(database)
    variants = ExamRepository(database).variants(exam.id)
    orders = {v.code: v for v in variants}
    for paper in results.results(exam.id):
        chosen = "".join(LETTERS[item.order.index("C")] for item in orders[paper.code].items)
        results.save(paper.id, chosen)
    stats = tally_questions(variants, results.results(exam.id))
    assert len(stats) == COUNT
    for stat in stats:
        assert dict(stat.choices) == {"C": 6}
        assert stat.rate == (1 if stat.question.answer == "C" else 0)


def test_tally_matches_scores_and_counts_blank_as_wrong(database):
    exam = new_exam(database)
    results = fill(database, exam, [10, 7, 4, 5, 0, None])
    first = results.results(exam.id)[0]
    results.save(first.id, "-*" + results.key(first.id)[2:])
    rows = results.results(exam.id)
    stats = tally_questions(ExamRepository(database).variants(exam.id), rows)
    assert sum(s.correct for s in stats) == sum(r.correct for r in rows) == 24
    assert all(s.total == 5 for s in stats)
    assert sum(s.choices["-"] + s.choices["*"] for s in stats) == 2
    topics = correct_rates(stats, lambda q: q.topic)
    assert sum(total for _, total in topics.values()) == 50


def test_history_keeps_every_exam_and_old_thresholds(database):
    first = new_exam(database, 1, "Đợt một")
    fill(database, first, [7, 3, None, 5, 5, 5])
    exams = ExamRepository(database)
    exams.set_thresholds(Thresholds(Fraction(9), Fraction(17, 2), Fraction(6)))
    second = new_exam(database, 20, "Đợt hai")
    fill(database, second, [7, 9, None, 5, 5, 5])
    assert exams.thresholds().text() == "9,17/2,6"
    people = group_people(ResultRepository(database).attempts(exams.exams()))
    assert len(people) == 6
    someone = next(p for p in people if p.full_name == "Người Giả 10")
    assert [a.exam.name for a in someone.attempts] == ["Đợt một", "Đợt hai"]
    # 7 điểm: khá theo mức cũ, đạt theo mức mới. Đổi cài đặt không đổi kết quả đợt trước.
    assert [a.grade for a in someone.done] == ["good", "passed"]
    improved = next(p for p in people if p.full_name == "Người Giả 11")
    assert improved.failed == 1 and improved.average == 6
    absent = next(p for p in people if p.full_name == "Người Giả 12")
    assert absent.latest is None and len(absent.attempts) == 2


@pytest.mark.parametrize("marks", [(7, 7, 5), (8, 7, 0), (8, 5, 7), (11, 7, 5)])
def test_wrong_thresholds_are_refused(database, marks):
    exams = ExamRepository(database)
    with pytest.raises(ValueError):
        exams.set_thresholds(Thresholds(*map(Fraction, marks)))
    assert exams.thresholds() == Thresholds()


def test_report_numbers_match(database, tmp_path):
    RosterRepository(database).add(1, SoldierInput("=1+1"))
    exam = new_exam(database)
    results = fill(database, exam, [10, 7, 4, 5, None, None, None])
    rows = results.results(exam.id)
    stats = tally_questions(ExamRepository(database).variants(exam.id), rows)
    path = tmp_path / "Báo cáo.xlsx"
    write_report(path, exam, rows, stats)
    book = load_workbook(path)
    assert book.sheetnames == ["Tổng hợp", "Từng người", "Câu hỏi"]
    total = next(r for r in book["Tổng hợp"].iter_rows(values_only=True) if r[0] == "Toàn đợt")
    assert total[1:] == (7, 4, 1, 1, 1, 1, 0.75, 6.5)
    people = list(book["Từng người"].iter_rows(values_only=True))
    assert len([r for r in people if r[7] == "Chưa nộp"]) == 3
    cells = [c for row in book["Từng người"].iter_rows() for c in row if c.value == "=1+1"]
    assert cells and all(cell.data_type == "s" or cell.quotePrefix for cell in cells)


# --- Sao lưu ---


def test_backup_round_trip_with_images(database, tmp_path):
    exam = new_exam(database)
    results = fill(database, exam, [10, 7, 4, 5, None, None])
    papers = results.results(exam.id)
    results.save(papers[0].id, papers[0].answers, image=b"anh cu")
    target = tmp_path / "sao luu.zip"
    assert save_backup(database, target) == 1
    assert [p.name for p in tmp_path.iterdir()].count("sao luu.zip.tam") == 0

    results.save(papers[0].id, papers[0].answers, image=b"anh moi")
    results.save(papers[4].id, papers[0].answers, image=b"anh them")
    RosterRepository(database).add(1, SoldierInput("Người Mới"))
    seen = []
    assert restore_backup(database, target, lambda *counts: seen.append(counts) or True)
    assert seen == [(6, 1)]
    assert results.results(exam.id) == papers
    assert RosterRepository(database).count() == 6
    assert [p.name for p in results.folder.iterdir()] == [f"{papers[0].id}.jpg"]
    assert results.image_path(papers[0].id).read_bytes() == b"anh cu"
    # Dữ liệu trước khi phục hồi vẫn lấy lại được.
    safety = next((database.path.parent / "backups").glob("data-truoc-phuc-hoi-*.zip"))
    assert restore_backup(database, safety)
    assert RosterRepository(database).count() == 7
    assert results.image_path(papers[0].id).read_bytes() == b"anh moi"


def test_restore_from_daily_copy_drops_only_foreign_images(database):
    exam = new_exam(database, 1)
    results = fill(database, exam, [10, None, None, None, None, None])
    old = results.results(exam.id)[0]
    results.save(old.id, old.answers, image=b"giu lai")
    copy = database.backup("thu")
    later = new_exam(database, 2)
    paper = results.results(later.id)[0]
    results.save(paper.id, results.key(paper.id), image=b"bo di")
    assert restore_backup(database, copy)
    assert results.image_path(old.id).exists()
    assert not results.image_path(paper.id).exists()


def test_declined_restore_changes_nothing(database, tmp_path):
    target = tmp_path / "a.zip"
    save_backup(database, target)
    RosterRepository(database).add(1, SoldierInput("Người Mới"))
    assert not restore_backup(database, target, lambda *_: False)
    assert RosterRepository(database).count() == 7


@pytest.mark.parametrize("name", ["hong.zip", "hong.db", "khac.db", "cat.zip"])
def test_bad_backup_is_refused(database, tmp_path, name):
    import sqlite3

    path = tmp_path / name
    path.write_bytes(b"khong phai ban sao luu" * 100)
    if name == "khac.db":
        path.unlink()
        other = sqlite3.connect(path)
        other.execute("CREATE TABLE khac(id)")
        other.commit()
        other.close()
    elif name == "cat.zip":
        save_backup(database, path)
        path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])
    with pytest.raises(ValueError):
        restore_backup(database, path)
    assert RosterRepository(database).count() == 6
    leftovers = {p.name for p in database.path.parent.iterdir() if p.is_dir()}
    assert leftovers <= {"backups", "scans"}


def test_ranking_shares_place_on_equal_scores(database):
    exam = Exam(1, "A", "Đợt", "", date(2026, 12, 1), 30, 4, 1, 5)
    marks = (("Lê An", 4), ("Vũ Bình", 3), ("Đỗ Ánh", 3), ("Hồ Cường", 1), ("Ngô Dũng", None))
    attempts = []
    for number, (name, correct) in enumerate(marks, start=1):
        done = {} if correct is None else {"answers": "ABCD", "correct": correct, "confirmed": True}
        attempts.append(Attempt(number, exam, Result(number, number, name, "B1", "101", 4, **done)))
    ranking = rank_exam(attempts)
    assert [(r.place, r.item.result.full_name) for r in ranking] == [
        (1, "Lê An"),
        (2, "Đỗ Ánh"),
        (2, "Vũ Bình"),
        (4, "Hồ Cường"),
    ]
    later = replace(exam, id=2, exam_date=date(2026, 12, 20))
    attempts.append(Attempt(4, later, replace(attempts[0].result, id=9, full_name="Hồ Cường")))
    people = group_people(attempts)
    # Hồ Cường: (2,5 + 10) / 2 = 6,25, vẫn sau hai người 7,5.
    assert [(r.place, r.item.average) for r in rank_people(people)] == [
        (1, 10),
        (2, Fraction(15, 2)),
        (2, Fraction(15, 2)),
        (4, Fraction(25, 4)),
    ]
    total = summarize_people(people, Thresholds())
    assert (total.participants, total.done, total.absent) == (5, 4, 1)
    assert total.grades == {"excellent": 1, "good": 2, "passed": 1, "failed": 0}
    assert total.pass_rate == 1 and total.average == Fraction(125, 16)
