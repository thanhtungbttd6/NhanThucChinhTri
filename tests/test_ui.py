import pytest
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.core.roster import SoldierInput
from app.data.database import Database
from app.importers.question_excel import sample_questions
from app.importers.soldier_excel import write_template
from app.ui import dialogs, sound
from app.ui.pages import soldiers as soldiers_module
from app.ui.pages.exam_dialogs import ExamViewDialog, ExportDialog
from app.ui.pages.question_dialogs import QuestionDialog, QuestionViewDialog
from app.ui.pages.soldier_dialogs import ImportDialog, SoldierDialog, SubUnitsDialog
from app.ui.pages.soldiers import ACTIONS
from app.ui.window import MainWindow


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
    window.open_feature("questions")
    assert window.stack.currentWidget() is window.questions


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
    pencil, trash = (box for box, *_ in page.delegate._action_boxes(cell))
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


@pytest.fixture
def bank(window):
    page = window.questions
    page.repo.add_missing(sample_questions()[:60])
    window.show_page(page)
    return page


def test_question_overview_filters_and_clears(bank):
    assert bank.overview.summary.total == 60
    QTest.mouseClick(bank.overview.tiles[1], Qt.MouseButton.LeftButton)
    assert {q.topic for q in bank.model.rows} == {bank.repo.topics()[1].name}
    bank.level_box.setCurrentIndex(1)
    assert {q.level for q in bank.model.rows} == {1}
    bank.clear_filters()
    assert len(bank.model.rows) == 60 and bank.overview.summary.isChecked()


def test_view_and_approve_in_sequence(bank):
    dialog = QuestionViewDialog(bank, bank.repo, bank.model.rows, 0)
    first, second = bank.model.rows[:2]
    dialog.toggle.click()
    assert dialog.current.id == second.id
    dialog._go(-1)
    assert dialog.current.approved and dialog.toggle.text() == "Bỏ duyệt"
    approved = [q.id for q in bank.repo.questions() if q.approved]
    assert approved == [first.id]


def test_bulk_approve_needs_confirmation(bank, monkeypatch):
    answers = iter((False, True))
    monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: next(answers))
    bank.select_topic(bank.repo.topics()[1].id)
    shown_ids = {q.id for q in bank.model.rows}
    bank.approve()
    assert not any(q.approved for q in bank.repo.questions())
    bank.approve()
    assert {q.id for q in bank.repo.questions() if q.approved} == shown_ids


def test_question_editor(bank, monkeypatch):
    question = bank.model.rows[0]
    dialog = QuestionDialog(bank, bank.repo, bank._all, question)
    dialog.save()
    assert next(q for q in bank.repo.questions() if q.id == question.id) == question

    dialog = QuestionDialog(bank, bank.repo, bank._all, None)
    dialog.save()
    assert dialog.saved_id is None and dialog.error.text()
    dialog.topic.setCurrentIndex(0)
    dialog.content.setPlainText(question.content.upper())
    for index, edit in enumerate(dialog.options):
        edit.setText(f"Phương án số {index}")
    dialog.save()
    assert dialog.error.text() == "Chưa chọn đáp án đúng."
    dialog.choices.button(2).click()
    monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: False)
    dialog.save()
    assert dialog.saved_id is None  # trùng nội dung, người dùng chọn xem lại
    dialog.content.setPlainText("Câu hỏi thử?")
    dialog.save()
    saved = next(q for q in bank.repo.questions() if q.id == dialog.saved_id)
    assert (saved.content, saved.answer, saved.approved) == ("Câu hỏi thử?", "C", True)


@pytest.fixture
def editor(window):
    window.questions.repo.add_missing(sample_questions())
    roster = window.soldiers.repo
    for unit in roster.sub_units():
        roster.add_many(unit.id, [SoldierInput(f"Người Giả {unit.id} {n}") for n in range(4)])
    window.show_page(window.exam_editor)
    return window.exam_editor


def test_exam_needs_name_people_and_approved_questions(window, editor):
    editor.go(2)
    assert editor.step == 0
    editor.info.name.setText("Đợt thử")
    editor.go(2)
    assert not editor.create_button.isEnabled()
    assert editor.structure.bank_button.isVisibleTo(editor)
    bank = window.questions.repo
    bank.set_status([q.id for q in bank.questions()], "approved")
    window.show_page(window.questions)
    window.show_page(editor)  # quay lại thì phần đang làm dở vẫn còn
    assert editor.step == 2 and editor.info.name.text() == "Đợt thử"
    assert editor.create_button.isEnabled()
    editor.people.uncheck_shown()
    assert not editor.create_button.isEnabled()


def test_exam_shares(window, editor):
    bank = window.questions.repo
    bank.set_status([q.id for q in bank.questions()], "approved")
    editor.on_show()
    structure = editor.structure
    first, second = list(structure.rows)[:2]
    structure.rows[first].check.click()
    assert first not in structure.topic_shares()
    assert sum(structure.topic_shares().values()) == 100
    structure.rows[first].check.click()
    assert sum(structure.topic_shares().values()) == 100
    structure.rows[second].share.set_value(90)
    assert structure.plan.problems and structure.topic_total.text() != "Tổng 100%"
    structure.split_evenly()
    assert not structure.plan.problems
    structure.split_by_stock()
    assert not structure.plan.problems


def test_create_view_and_export_exam(window, editor, monkeypatch, tmp_path):
    bank = window.questions.repo
    bank.set_status([q.id for q in bank.questions()], "approved")
    editor.on_show()
    monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: False)
    editor.info.name.setText("Quý I/2027: thử")
    editor.info.unit.setText("Đại đội giả")
    editor.info.questions.set_value(20)
    unit = window.soldiers.repo.sub_units()[1]
    editor.people._toggle_unit(unit.id, False)
    editor.people.toggle_row(0)
    editor.go(2)
    editor.create_button.click()
    assert window.stack.currentWidget() is window.exams
    exam = window.exams.model.rows[0]
    assert (exam.participant_count, exam.question_count, exam.variant_count) == (7, 20, 4)
    assert window.db.get_setting("exam_unit") == "Đại đội giả"
    view = ExamViewDialog(window.exams, window.exams.repo, exam)
    assert not view.preview.pixmap().isNull()

    repo = window.exams.repo
    dialog = ExportDialog(window.exams, exam, repo.variants(exam.id), repo.papers(exam.id))
    for check in dialog.checks:
        check.setChecked(True)
    # Chạy vòng lặp như ứng dụng thật: QTest.qWait giữ khóa Python nên luồng nền không chạy được.
    QTimer.singleShot(0, dialog, lambda: dialog.export(tmp_path))
    QTimer.singleShot(60000, dialog, lambda: dialog.done(2))
    assert dialog.exec() == 1
    assert dialog.folder.parent == tmp_path and "/" not in dialog.folder.name
    files = sorted(path.name for path in dialog.folder.iterdir())
    assert files == ["Dap an.pdf", "De theo ma.pdf", "De va phieu tung nguoi.pdf"] + [
        "Phieu tra loi.pdf"
    ]


def test_leaving_editor_asks_first(window, editor, monkeypatch):
    answers = iter((False, True))
    monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: next(answers))
    editor.info.name.setText("Đợt thử")
    window._escape()
    assert window.stack.currentWidget() is editor
    window._escape()
    assert window.stack.currentWidget() is window.exams
    window.show_page(editor)
    assert editor.info.name.text() == ""


def test_sound_choice_is_saved(window):
    before = sound.is_enabled()
    window.home.sound_button.click()
    assert window.db.get_setting("sound") == ("0" if before else "1")
    window.home.sound_button.click()
    assert sound.is_enabled() is before


def test_sound_files_exist():
    from app.paths import ASSETS

    assert all((ASSETS / "sounds" / f"{name}.wav").is_file() for name in sound.NAMES)
