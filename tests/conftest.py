import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from app.core.roster import SoldierInput
from app.data.database import Database
from app.importers.question_excel import sample_questions
from app.ui import dialogs, theme
from app.ui.window import MainWindow


@pytest.fixture(scope="session")
def app():
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


@pytest.fixture
def window(app, tmp_path):
    database = Database(tmp_path / "t.db")
    window = MainWindow(database)
    window.resize(1366, 728)
    window.show()
    yield window
    window.force_close()
    database.close()


@pytest.fixture
def page(window):
    page = window.soldiers
    units = page.repo.sub_units()
    page.repo.add(units[0].id, SoldierInput("Lê Văn Bình", "Hạ sĩ", "Chiến sĩ", "Huế"))
    page.repo.add(units[1].id, SoldierInput("Đỗ An", "Binh nhì", "Chiến sĩ", "Hà Nội"))
    window.show_page(page)
    return page


@pytest.fixture
def editor(window):
    window.questions.repo.add_missing(sample_questions())
    roster = window.soldiers.repo
    for unit in roster.sub_units():
        roster.add_many(unit.id, [SoldierInput(f"Người Giả {unit.id} {n}") for n in range(4)])
    window.show_page(window.exam_editor)
    return window.exam_editor


@pytest.fixture
def scan(window, editor, monkeypatch):
    """Đợt 30 câu, 12 người, đang mở trang Chấm phiếu."""
    bank = window.questions.repo
    bank.set_status([q.id for q in bank.questions()], "approved")
    monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: False)
    editor.on_show()
    editor.info.name.setText("Đợt thử")
    editor.create_button.setEnabled(True)
    editor.create()
    window.show_page(window.scan)
    return window.scan


@pytest.fixture
def graded(window, scan):
    """Đợt có 12 người, hai người đã chấm: một đúng hết, một sai hết."""
    first, second = scan.repo.results(scan.exam_id)[:2]
    key = scan.repo.key(first.id)
    scan.repo.save(first.id, key)
    scan.repo.save(second.id, "-" * len(key))
    return window


@pytest.fixture
def stats(graded):
    page = graded.stats
    graded.show_page(page)
    return page
