import shutil
from collections import Counter

import pytest
from PySide6.QtWidgets import QApplication

from app import demo
from app.core.grading import DONE, REVIEW, grade_counts
from app.core.questions import APPROVED, DRAFT
from app.core.roster import SoldierInput
from app.data.database import Database
from app.data.exam_repository import ExamRepository
from app.data.question_repository import QuestionRepository
from app.data.result_repository import ResultRepository
from app.data.roster_repository import RosterRepository
from app.importers.question_excel import sample_questions
from app.ui import dialogs
from app.ui import session as session_module
from app.ui.pages.scan_dialogs import ResultDialog
from app.ui.session import Session


@pytest.fixture(scope="module")
def folder(app, tmp_path_factory):
    folder = tmp_path_factory.mktemp("mau") / demo.FOLDER
    demo.create_demo(folder)
    return folder


def test_demo_has_what_was_asked_for(folder):
    database = Database(folder / "data.db")
    units = Counter(s.sub_unit_name for s in RosterRepository(database).soldiers())
    assert sorted(units.values()) == [13, 13, 14]
    stored = QuestionRepository(database).questions()
    assert len(stored) == 300 and {q.status for q in stored} == {APPROVED}
    assert [q.content for q in stored] == [q.content for q in sample_questions()]
    exams, results = ExamRepository(database).exams(), ResultRepository(database)
    waiting, *graded = exams
    assert len(graded) == 4 and len({e.name for e in exams}) == 5
    for exam in graded:
        rows = results.results(exam.id)
        assert len(rows) == 40 and {r.status for r in rows} == {DONE}
        assert all(grade_counts(rows, exam.thresholds).values())  # đủ cả bốn mức
        assert exam.finished
    assert (waiting.participant_count, waiting.variant_count) == (5, 3)
    assert waiting.question_count == 20 and waiting.graded_count == 0
    database.close()
    names = {path.name for path in (folder / demo.FILES).glob("*.pdf")}
    assert {
        "Đề kiểm tra.pdf",
        "Phiếu trả lời của một người.pdf",
        "Đáp án cho cán bộ.pdf",
    } <= names


def test_sample_photos_are_approved_one_by_one(folder, window_for, monkeypatch, tmp_path):
    copy = tmp_path / "mau"
    shutil.copytree(folder, copy)
    window = window_for(copy / "data.db")
    window.show()
    page = window.scan
    window.show_page(page)
    assert page.exam_box.count() == 1  # chỉ còn đợt chưa chấm
    seen, notes = [], []

    def approve(dialog):
        """Bấm Duyệt cho từng người như cán bộ."""
        assert {r.status for r in dialog.results} == {REVIEW}
        for _ in range(len(dialog.results)):
            seen.append(dialog.current.full_name)
            dialog.confirm()
        return 1

    monkeypatch.setattr(ResultDialog, "exec", approve)
    monkeypatch.setattr(dialogs, "inform", lambda *args: notes.append(args[2]))
    monkeypatch.setattr(dialogs, "confirm", lambda *args: notes.append(args[2]) or True)
    photos = sorted(p for p in (copy / demo.FILES).rglob("Phiếu 0*"))
    assert {p.suffix for p in photos} == {".jpg", ".png"}
    page.start(photos)
    while page.busy:
        QApplication.processEvents()
    QApplication.processEvents()
    assert len(set(seen)) == 5 and notes == ["Đã chấm xong cả đợt"]
    assert window.stack.currentWidget() is window.stats
    assert window.stats.exam_id == page.exam_id and window.stats.exam.graded_count == 5
    window.show_page(page)
    assert page.content.currentWidget() is page.empty  # không còn đợt nào phải chấm


def test_outdated_or_bundled_demo(folder, tmp_path, monkeypatch):
    target = tmp_path / demo.FOLDER
    assert demo.is_current(folder) and not demo.is_current(target)
    monkeypatch.setattr(demo, "BUNDLED", folder)
    monkeypatch.setattr(demo, "_build", None)  # có bộ đóng kèm thì không tạo lại
    demo.create_demo(target)
    assert demo.is_current(target)
    (target / "phien-ban.txt").write_text("1")
    assert not demo.is_current(target)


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
        shutil.copytree(folder, target)

    monkeypatch.setattr(session_module, "create_demo", quick)
    session = Session(tmp_path)
    own = session.window
    own.show()
    roster = RosterRepository(own.db)
    roster.add(roster.sub_units()[0].id, SoldierInput("Người Của Tôi"))
    QuestionRepository(own.db).add_missing(sample_questions()[:3])
    own.data_switch.click()
    app.processEvents()
    assert session.window is not own and session.window.isVisible()
    assert session.window.soldiers.repo.count() == 40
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
