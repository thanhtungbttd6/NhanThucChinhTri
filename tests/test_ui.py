import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.core.roster import SoldierInput
from app.data.database import Database
from app.importers.soldier_excel import write_template
from app.ui import dialogs, sound, theme
from app.ui.pages import soldiers as soldiers_module
from app.ui.pages.soldier_dialogs import ImportDialog, SoldierDialog, SubUnitsDialog
from app.ui.pages.soldiers import ACTIONS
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
    window.close()
    database.close()


@pytest.fixture
def page(window):
    page = window.soldiers
    units = page.repo.sub_units()
    page.repo.add(units[0].id, SoldierInput("Lê Văn Bình", "Hạ sĩ", "Chiến sĩ", "Huế"))
    page.repo.add(units[1].id, SoldierInput("Đỗ An", "Binh nhì", "Chiến sĩ", "Hà Nội"))
    window.show_page(page)
    return page


def shown(page):
    return [s.full_name for s in page.model.rows]


def test_navigation(window):
    QTest.mouseClick(window.welcome.start_button, Qt.MouseButton.LeftButton)
    assert window.stack.currentWidget() is window.home
    QTest.keyClick(window.home.cards["soldiers"], Qt.Key.Key_Return)
    assert window.stack.currentWidget() is window.soldiers
    window._escape()
    assert window.stack.currentWidget() is window.home


@pytest.mark.parametrize(("width", "columns"), [(1366, 4), (1093, 3), (1000, 3)])
def test_home_cards_fit_without_clipping(window, width, columns):
    window.show_page(window.home)
    window.resize(width, 640)
    QApplication.processEvents()
    assert window.home._columns == columns
    for card in window.home.cards.values():
        left = card.mapTo(window, QPoint(0, 0)).x()
        assert left >= 0 and left + card.width() <= width


def test_search_filter_and_sort(page):
    assert shown(page) == ["Đỗ An", "Lê Văn Bình"]
    page._sort_by(1)
    assert shown(page) == ["Lê Văn Bình", "Đỗ An"]
    page._sort_by(2)
    assert shown(page) == ["Đỗ An", "Lê Văn Bình"]
    page.search.setText("do an")
    assert shown(page) == ["Đỗ An"]
    page.unit_box.setCurrentIndex(1)
    assert shown(page) == []
    page.clear_filters()
    assert len(shown(page)) == 2


def test_edit_and_delete_icons_act_on_clicked_row(page, monkeypatch):
    calls = []
    monkeypatch.setattr(page, "_open_editor", lambda soldier: calls.append(soldier.full_name))
    monkeypatch.setattr(soldiers_module.dialogs, "confirm", lambda *a, **k: True)
    cell = page.table.visualRect(page.model.index(1, ACTIONS))
    pencil, trash = page.delegate._action_rects(cell)
    left = Qt.MouseButton.LeftButton
    QTest.mouseClick(page.table.viewport(), left, pos=pencil.center())
    assert calls == ["Lê Văn Bình"]
    QTest.mouseClick(page.table.viewport(), left, pos=trash.center())
    assert [s.full_name for s in page.repo.soldiers()] == ["Đỗ An"]


def test_cancelled_delete_keeps_data(page, monkeypatch):
    monkeypatch.setattr(soldiers_module.dialogs, "confirm", lambda *a, **k: False)
    page.delete(page.model.rows)
    assert page.repo.count() == 2


def test_add_requires_name_and_unit(page):
    dialog = SoldierDialog(page, page.repo, page._all, None, None)
    dialog.save()
    assert dialog.errors["full_name"].text() and dialog.errors["unit"].text()
    assert page.repo.count() == 2
    dialog.inputs["full_name"].setText("  Trần   Cường ")
    dialog.inputs["unit"].setCurrentIndex(1)
    dialog.save()
    assert dialog.saved_name == "Trần Cường"
    page.reload(dialog.saved_id)
    assert "Trần Cường" in shown(page)


def test_edit_keeps_every_field_and_asks_before_moving(page, monkeypatch):
    soldier = page.model.rows[0]
    dialog = SoldierDialog(page, page.repo, page._all, soldier, None)
    dialog.save()
    assert next(s for s in page.repo.soldiers() if s.id == soldier.id) == soldier
    asked = []
    monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: asked.append(a[2]) or False)
    dialog = SoldierDialog(page, page.repo, page._all, soldier, None)
    dialog.inputs["unit"].setCurrentIndex(3)
    dialog.save()
    assert asked == ["Chuyển đơn vị?"]
    assert next(s for s in page.repo.soldiers() if s.id == soldier.id) == soldier


def test_import_skips_bad_rows(page, tmp_path):
    from openpyxl import load_workbook

    path = tmp_path / "Danh sách.xlsx"
    write_template(path)
    book = load_workbook(path)
    for row, name in ((5, "Vũ Hải"), (6, None), (7, "Lê Văn Bình")):
        book.active.cell(row, 2, name)
        book.active.cell(row, 5, "Huế")
    book.save(path)
    dialog = ImportDialog(page, page.repo, page.repo.sub_units()[0].id)
    dialog.load(path)
    assert dialog.import_button.text() == "Nhập 1 chiến sĩ"
    dialog.commit()
    assert (dialog.imported, page.repo.count()) == (1, 3)


def test_sub_units_dialog(page):
    dialog = SubUnitsDialog(page, page.repo)
    dialog.name.setText("Tiểu đội cối")
    dialog.add()
    dialog.name.setText("Tiểu đội cối")
    dialog.add()
    assert "đã có" in dialog.error.text()
    assert len(page.repo.sub_units()) == 4


def test_message_dialog_delete_defaults_to_cancel(window):
    dialog = dialogs.MessageDialog(window, "delete", "Xóa?", "", "Xóa", "Hủy")
    dialog.show()
    QTest.keyClick(dialog, Qt.Key.Key_Return)
    assert dialog.result() == 0 and not dialog.isVisible()


def test_sound_choice_is_saved(window):
    before = sound.is_enabled()
    window.home.sound_button.click()
    assert window.db.get_setting("sound") == ("0" if before else "1")
    window.home.sound_button.click()
    assert sound.is_enabled() is before


def test_sound_files_exist():
    from app.paths import ASSETS

    assert all((ASSETS / "sounds" / f"{name}.wav").is_file() for name in sound.NAMES)
