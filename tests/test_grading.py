import random
from dataclasses import replace
from datetime import date
from fractions import Fraction

import numpy as np
import pytest

from app.core.exams import ExamInput, even_shares, sheet_code
from app.core.grading import (
    ABSENT,
    DONE,
    EXCELLENT,
    FAILED,
    GOOD,
    PASSED,
    REVIEW,
    Thresholds,
    count_correct,
    format_score,
    grade_counts,
    read_marks,
    score,
)
from app.core.questions import APPROVED
from app.core.roster import SoldierInput
from app.data.database import Database
from app.data.exam_repository import ExamRepository
from app.data.question_repository import QuestionRepository
from app.data.result_repository import ResultRepository
from app.data.roster_repository import RosterRepository
from app.demo.photos import answered_photo, save
from app.importers.question_excel import sample_questions
from app.sheet.reader import load_pages, read_sheet


@pytest.fixture
def database(tmp_path):
    database = Database(tmp_path / "t.db")
    questions = QuestionRepository(database)
    questions.add_many(sample_questions(), APPROVED)
    roster = RosterRepository(database)
    unit = roster.sub_units()[0].id
    roster.add_many(unit, [SoldierInput(f"Người Giả {n}") for n in range(4)])
    topics = [t.id for t in questions.topics()]
    item = ExamInput(
        "Đợt thử", "", date(2026, 12, 26), 45, 30, 2, even_shares(topics), {1: 30, 2: 50, 3: 20}
    )
    ExamRepository(database).create(
        item, questions.questions(), roster.soldiers(), random.Random(3)
    )
    yield database
    database.close()


def exam_of(database):
    return ExamRepository(database).exams()[0]


@pytest.mark.parametrize(
    ("correct", "total", "grade"),
    [
        (24, 30, EXCELLENT),  # đúng 8
        (23, 30, GOOD),
        (21, 30, GOOD),  # đúng 7
        (20, 30, PASSED),
        (15, 30, PASSED),  # đúng 5
        (14, 30, FAILED),
        (0, 30, FAILED),
        (30, 30, EXCELLENT),
        (47, 59, GOOD),  # 7,966: không được làm tròn lên 8
        (41, 59, PASSED),  # 6,949
        (29, 59, FAILED),  # 4,915
    ],
)
def test_grade_boundaries(correct, total, grade):
    assert Thresholds().grade(score(correct, total)) == grade


def test_thresholds_accept_decimals():
    limits = Thresholds.parse("8.5,7,5")
    assert limits.grade(Fraction(17, 2)) == EXCELLENT
    assert limits.grade(Fraction(849, 100)) == GOOD


def test_format_score():
    values = (Fraction(25, 3), Fraction(15, 2), Fraction(10), Fraction(0), Fraction(20, 3))
    assert [format_score(v) for v in values] == ["8,33", "7,5", "10", "0", "6,67"]


def test_blank_and_multiple_are_wrong():
    assert count_correct("A-*D", "ABCD") == 2
    with pytest.raises(ValueError):
        count_correct("ABC", "ABCD")


def test_read_marks_flags_every_doubt():
    marks = read_marks(
        [
            (0.9, 0, 0, 0),  # rõ
            (0, 0, 0, 0),  # trống
            (0.9, 0, 0.8, 0),  # hai ô
            (0.9, 0.3, 0, 0),  # tẩy chưa sạch
            (0, 0.3, 0, 0),  # tô mờ
            (0.1, 0.1, 0.1, 0.95),
        ]
    )
    assert marks.answers == "A-*A-D"
    assert marks.doubts == (2, 3, 4, 5)


def test_save_uses_key_of_own_variant(database):
    repo, exam = ResultRepository(database), exam_of(database)
    variants = {v.code: v for v in ExamRepository(database).variants(exam.id)}
    for result in repo.results(exam.id):
        key = repo.key(result.id)
        assert key == "".join(item.answer for item in variants[result.code].items)
        repo.save(result.id, key)
    results = repo.results(exam.id)
    assert all(r.correct == 30 and r.status == DONE for r in results)
    assert repo.key(results[0].id) != repo.key(results[1].id)
    assert exam_of(database).graded_count == 4


def test_unconfirmed_sheet_is_not_counted(database):
    repo, exam = ResultRepository(database), exam_of(database)
    first, second = repo.results(exam.id)[:2]
    repo.save(first.id, "-" * 30, [1, 2], confirmed=False, image=b"anh")
    repo.save(second.id, "-" * 30)
    results = repo.results(exam.id)
    assert [r.status for r in results] == [REVIEW, DONE, ABSENT, ABSENT]
    assert results[0].doubts == (1, 2)
    assert grade_counts(results, exam.thresholds)[FAILED] == 1
    assert repo.image_path(first.id).read_bytes() == b"anh"
    repo.save(first.id, "A" * 30)  # xác nhận lại thì giữ ảnh cũ
    assert repo.image_path(first.id).exists()
    repo.delete([first.id])
    assert repo.result(first.id).status == ABSENT and not repo.image_path(first.id).exists()


def test_find_by_sheet_code(database):
    repo, exam = ResultRepository(database), exam_of(database)
    exam_id, result = repo.find(sheet_code(exam.uid, 2))
    assert (exam_id, result.number) == (exam.id, 2)
    for code in ("", "SAI", f"{exam.uid}-099", f"{exam.uid}-2", "KHAC22-002"):
        assert repo.find(code) is None


def test_graded_soldier_is_hidden_not_deleted(database):
    roster, repo = RosterRepository(database), ResultRepository(database)
    exam = exam_of(database)
    papers = ExamRepository(database).papers(exam.id)
    repo.save(papers[0].id, "A" * 30)
    roster.delete([papers[0].soldier_id, papers[1].soldier_id])
    assert roster.count() == 2 and roster.sub_units()[0].soldier_count == 2
    kept = {p.number: p.soldier_id for p in ExamRepository(database).papers(exam.id)}
    assert kept[1] == papers[0].soldier_id and kept[2] is None
    with pytest.raises(ValueError):
        roster.delete_sub_unit(roster.sub_units()[0].id)


def test_deleting_exam_removes_results_and_images(database):
    repo, exam = ResultRepository(database), exam_of(database)
    result = repo.results(exam.id)[0]
    repo.save(result.id, "A" * 30, image=b"anh")
    ExamRepository(database).delete([exam.id])
    assert database.query("SELECT COUNT(*) AS n FROM results")[0]["n"] == 0
    assert not repo.image_path(result.id).exists()


def test_photo_to_score(app, database, tmp_path):
    """Đi trọn đường từ ảnh chụp tới điểm, gồm cả câu trống, tô hai ô và tô mờ."""
    repo, exam = ResultRepository(database), exam_of(database)
    rng = np.random.default_rng(9)
    paper = ExamRepository(database).papers(exam.id)[1]
    key = repo.key(paper.id)
    wrong = "B" if key[0] != "B" else "C"
    written = wrong + "-*~" + key[4:]
    path = tmp_path / "Ảnh phiếu số 2.jpg"
    save(path, answered_photo(exam, paper, written, rng, 5))
    scan = read_sheet(next(load_pages(path)))
    exam_id, result = repo.find(scan.code)
    marks = read_marks(scan.fill[:30])
    assert result.id == paper.id
    assert marks.answers == wrong + "-*-" + key[4:]
    assert marks.doubts == (2, 3, 4)
    repo.save(result.id, marks.answers, marks.doubts, False, scan.jpeg())
    assert repo.result(result.id).correct == 26


def test_unreadable_files_have_clear_reason(tmp_path):
    for name, reason in (("a.heic", "HEIC"), ("b.pdf", "PDF"), ("c.jpg", "không phải ảnh")):
        path = tmp_path / name
        path.write_bytes(b"x")
        with pytest.raises(ValueError, match=reason):
            next(load_pages(path))
    (tmp_path / "rong.png").write_bytes(b"")
    with pytest.raises(ValueError):
        next(load_pages(tmp_path / "rong.png"))


def test_result_defaults(database):
    result = ResultRepository(database).results(exam_of(database).id)[0]
    assert result.status == ABSENT
    assert replace(result, answers="A" * 30, confirmed=True).status == DONE
