import shutil
from collections import Counter

import pytest
from PySide6.QtWidgets import QApplication

from app import demo
from app.core.grading import ABSENT, DONE, REVIEW, grade_counts
from app.core.questions import DRAFT
from app.core.roster import SoldierInput
from app.data.database import Database
from app.data.exam_repository import ExamRepository
from app.data.question_repository import QuestionRepository
from app.data.result_repository import ResultRepository
from app.data.roster_repository import RosterRepository
from app.importers.question_excel import sample_questions
from app.ui import dialogs
from app.ui import session as session_module
from app.ui.session import Session


@pytest.fixture(scope="module")
def folder(app, tmp_path_factory):
    folder = tmp_path_factory.mktemp("mau") / demo.FOLDER
    demo.create_demo(folder)
    return folder


def test_demo_has_what_was_asked_for(folder):
    database = Database(folder / "data.db")
    units = Counter(s.sub_unit_name for s in RosterRepository(database).soldiers())
    assert sorted(units.values()) == [16, 17, 17]
    stored = QuestionRepository(database).questions()
    assert [q.content for q in stored] == [q.content for q in sample_questions()]
    exams, results = ExamRepository(database).exams(), ResultRepository(database)
    assert len(exams) == 4 and len({e.name for e in exams}) == 4
    for exam in exams:
        rows = results.results(exam.id)
        assert all(grade_counts(rows, exam.thresholds).values())  # đủ cả bốn mức
        assert any(r.status == ABSENT for r in rows)
    states = Counter(r.status for r in results.results(exams[0].id))
    assert states[REVIEW] == 3 and states[DONE] > 30
    database.close()


def test_sample_photos_can_be_graded(folder, window_for):
    window = window_for(folder / "data.db")
    page = window.scan
    window.show_page(page)
    waiting = sum(r.status == ABSENT for r in page._all)
    outcome = []
    original = dialogs.inform
    dialogs.inform = lambda *args: outcome.append(args[-1])
    confirm, dialogs.confirm = dialogs.confirm, lambda *args: outcome.append(args[-1]) and False
    try:
        page.start(sorted((folder / demo.FILES).glob("*.jpg")))
        while page.busy:
            QApplication.processEvents()
        QApplication.processEvents()
    finally:
        dialogs.inform, dialogs.confirm = original, confirm
    assert waiting - sum(r.status == ABSENT for r in page._all) == 6


@pytest.fixture
def window_for(app):
    from app.ui.window import MainWindow

    opened = []

    def make(path):
        opened.append(MainWindow(Database(path), demo=True))
        return opened[-1]

    yield make
    for window in opened:
        window.force_close()
        window.db.close()


def test_switching_keeps_own_data(app, tmp_path, folder, monkeypatch):
    made = []

    def quick(target, progress):
        made.append(target)
        if not target.exists():
            shutil.copytree(folder, target)

    monkeypatch.setattr(session_module, "create_demo", quick)
    session = Session(tmp_path)
    own = session.window
    own.show()
    roster = RosterRepository(own.db)
    roster.add(roster.sub_units()[0].id, SoldierInput("Người Của Tôi"))
    QuestionRepository(own.db).add_missing(sample_questions()[:3])
    own.home.open_demo.emit()
    app.processEvents()
    assert session.window is not own and session.window.isVisible()
    assert session.window.soldiers.repo.count() == 50
    session.switch(demo=False)
    window = session.window
    assert [s.full_name for s in window.soldiers.repo.soldiers()] == ["Người Của Tôi"]
    assert {q.status for q in window.questions.repo.questions()} == {DRAFT}
    assert window.exams.repo.count() == 0
    session.switch(demo=True)
    assert len(made) == 1  # lần sau mở lại ngay, không tạo lại
    session.window.force_close()
    session.close()


def test_failed_demo_returns_to_own_data(app, tmp_path, monkeypatch):
    def broken(*_):
        raise OSError("hết chỗ")

    monkeypatch.setattr(session_module, "create_demo", broken)
    shown = []
    monkeypatch.setattr(dialogs, "inform", lambda *args: shown.append(args[2]))
    session = Session(tmp_path)
    own = session.window
    own.show()
    session.switch(demo=True)
    assert session.window is own and shown == ["Chưa tạo được dữ liệu mẫu"]
    own.force_close()
    session.close()
