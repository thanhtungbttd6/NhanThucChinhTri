import sys

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QEventLoop, QPoint, Qt, QTimer
from PySide6.QtGui import QHelpEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from app.demo.lecture import write_pdf as write_lecture
from app.demo.photos import DPI, answered_photo, photograph, printed, save, shade
from app.importers.question_excel import sample_questions
from app.importers.soldier_excel import write_template
from app.sheet import layout as sl
from app.ui import dialogs, sound
from app.ui.pages import soldiers as soldiers_module
from app.ui.pages.exam_dialogs import ExamViewDialog, ExportDialog
from app.ui.pages.pdf import DraftDialog, PageDialog
from app.ui.pages.question_dialogs import QuestionDialog, QuestionViewDialog
from app.ui.pages.scan_dialogs import AssignDialog, ResultDialog
from app.ui.pages.soldier_dialogs import ImportDialog, SoldierDialog, SubUnitsDialog
from app.ui.pages.soldiers import ACTIONS
from app.ui.pages.stats import ALL_EXAMS, OVERALL_RANKING, PEOPLE, QUESTIONS, RANKING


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


def test_hovering_empty_area_of_a_table(page, monkeypatch):
    """Rê chuột vào vùng trống dưới dòng cuối từng làm phần mềm báo lỗi."""
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *error: errors.append(error))
    view = page.table.viewport()
    last = page.table.visualRect(page.model.index(len(page.model.rows) - 1, 0))
    for y in (last.center().y(), last.bottom() + 40):
        for x in (20, view.width() - 30):
            spot = QPoint(x, y)
            event = QHelpEvent(QEvent.Type.ToolTip, spot, view.mapToGlobal(spot))
            QApplication.sendEvent(view, event)
    assert not errors


def test_long_path_in_dialog_is_not_cut(window):
    path = "C:\\Users\\nguoidung\\AppData\\Local\\NhanThucChinhTri\\backups\\app.log"
    dialog = dialogs.MessageDialog(window, "error", "Có lỗi", path, "Đã hiểu")
    text = next(w for w in dialog.findChildren(QLabel) if "app.log" in w.text())
    assert text.minimumSizeHint().width() <= 430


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


def run_scan(scan, paths, monkeypatch, approve=lambda dialog: 0):
    """Nhập ảnh như người dùng, trả về nội dung bản tóm tắt cuối."""
    loop, messages = QEventLoop(), []
    monkeypatch.setattr(ResultDialog, "exec", approve)

    def summary():
        original()
        QTimer.singleShot(0, loop.quit)  # sau khi cửa sổ duyệt đã mở và đóng

    original = scan._summary
    monkeypatch.setattr(scan, "_summary", summary)
    monkeypatch.setattr(dialogs, "inform", lambda *a: messages.append(a[3]))
    QTimer.singleShot(60000, loop, lambda: loop.exit(1))
    scan.start(paths)
    assert loop.exec() == 0
    monkeypatch.setattr(scan, "_summary", original)
    return messages[0] if messages else ""


def test_scan_photos(scan, monkeypatch, tmp_path):
    exam, rng = scan.exam, np.random.default_rng(4)
    papers = scan.exams.papers(exam.id)
    key = scan.repo.key(papers[0].id)
    save(tmp_path / "1.jpg", answered_photo(exam, papers[0], key, rng))
    save(tmp_path / "2.jpg", answered_photo(exam, papers[1], "-" + "A" * 29, rng))
    (tmp_path / "3.jpg").write_bytes(b"hong")
    paths = sorted(tmp_path.glob("*.jpg"))

    def approve_first(dialog):
        assert dialog.approving and len(dialog.results) == 2
        dialog.confirm()
        assert dialog.index == 1 and dialog.approved == {papers[0].id}

    text = run_scan(scan, paths, monkeypatch, approve_first)
    assert "3.jpg" in text
    assert [r.status for r in scan._all[:3]] == ["done", "review", "absent"]
    assert scan._all[0].correct == 30
    assert scan.tiles["excellent"].value == 1 and scan.tiles["review"].value == 1
    assert len(scan._failed) == 1 and scan._failed[0].startswith("3.jpg")

    # Nhập lại cùng ảnh không đổi gì; ảnh khác của cùng người thì hỏi và giữ kết quả cũ.
    other = tmp_path / "khac.jpg"
    save(other, answered_photo(exam, papers[0], "B" * 30, rng))
    text = run_scan(scan, [paths[0], other], monkeypatch)
    assert "2 ảnh trùng" in text and scan.repo.result(papers[0].id).correct == 30
    # Phiếu đã đọc nhưng chưa duyệt, nhập lại ảnh thì vẫn được mời duyệt.
    asked = []
    run_scan(scan, [paths[1]], monkeypatch, lambda d: asked.append(d.current.id))
    assert asked == [papers[1].id]
    monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: True)
    run_scan(scan, [other], monkeypatch)
    assert scan.repo.result(papers[0].id).answers == "B" * 30


def test_closing_an_exam_with_absent_people(window, scan, monkeypatch):
    for result in scan._all[:3]:
        scan.repo.save(result.id, scan.repo.key(result.id))
    scan.reload()
    assert not scan.exam.finished and scan.close_button.isVisible()
    window.show_page(window.exams)
    assert window.exams.model.index(0, 5).data() == "Đang chấm 3/12"
    window.show_page(scan)
    answers = iter([True, False])
    monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: next(answers))
    scan.close_button.click()
    exam_id = scan.exam_id
    window.show_page(window.exams)
    assert window.exams.model.index(0, 5).data() == "Đã chấm 3/12"
    window.show_page(scan)
    assert scan.exam is None and scan.content.currentWidget() is scan.empty
    # Từ danh sách đợt vẫn mở lại được để chấm bổ sung.
    window.exams.grade.emit(exam_id)
    assert scan.exam_id == exam_id and scan.import_button.isEnabled()


def test_sheet_without_qr_is_assigned_by_hand(scan, monkeypatch, tmp_path):
    exam, rng = scan.exam, np.random.default_rng(4)
    paper = scan.exams.papers(exam.id)[4]
    page = printed(exam, paper)
    size = DPI / 25.4
    left, top = sl.FRAME_LEFT + sl.QR_LEFT, sl.FRAME_TOP + sl.QR_TOP
    page[round(top * size) : round((top + 23) * size), round(left * size) :][
        :, : round(23 * size)
    ] = 255
    for question in range(30):
        shade(page, sl.LAYOUTS[0], question, 0, rng)
    save(tmp_path / "mat-ma.jpg", photograph(page, rng))

    def choose(dialog):
        assert not dialog.save.isEnabled()
        dialog.box.setCurrentIndex(4)
        return dialog.save.isEnabled()

    monkeypatch.setattr(AssignDialog, "exec", choose)
    run_scan(scan, [tmp_path / "mat-ma.jpg"], monkeypatch)
    assert scan.repo.result(paper.id).answers == "A" * 30


def test_correct_answers_on_sheet(scan):
    dialog = ResultDialog(scan, scan.repo, scan.exam, scan.model.rows, 0)
    dialog.show()
    QApplication.processEvents()
    view = dialog.view
    assert not dialog.confirm_button.isEnabled()
    option = "ABCD".index(view.key[0])
    left = Qt.MouseButton.LeftButton
    QTest.mouseClick(view, left, pos=view.center(0, option).toPoint())
    # Nhập tay thì chưa hiện điểm, và chưa nhập gì thì không xác nhận được.
    assert dialog.correct.text() == "Đã nhập 1 trên 30 câu"
    assert dialog.score.isHidden()
    first = dialog.current.id
    dialog.confirm()
    assert scan.repo.result(first).correct == 1 and dialog.index == 1
    # Sửa rồi đóng thì hỏi trước (ở đây trả lời "Ở lại").
    QTest.mouseClick(view, left, pos=view.center(0, 0).toPoint())
    dialog._go(1)
    assert dialog.index == 1


def test_sound_choice_is_saved(window):
    before = sound.is_enabled()
    window.home.sound_button.click()
    assert window.db.get_setting("sound") == ("0" if before else "1")
    window.home.sound_button.click()
    assert sound.is_enabled() is before


def test_sound_files_exist():
    from app.paths import ASSETS

    assert all((ASSETS / "sounds" / f"{name}.wav").is_file() for name in sound.NAMES)


# --- Thống kê và cài đặt ---


def test_soldier_list_shows_average_and_grade(graded):
    page = graded.soldiers
    graded.show_page(page)
    assert sorted(page.delegate.standings.values()) == [(0, "failed"), (10, "excellent")]
    page.grab()  # vẽ được cả người có điểm và người chưa có điểm


def test_stats_without_results_points_to_next_step(window):
    window.show_page(window.stats)
    assert window.stats.content.currentWidget() is window.stats.empty
    assert not window.stats.export_button.isEnabled()
    QTest.mouseClick(window.stats.go_button, Qt.MouseButton.LeftButton)
    assert window.stack.currentWidget() is window.exams


def test_stats_views(stats, tmp_path, monkeypatch):
    assert stats.overview.numbers["done"].text() == "2/12"
    assert stats.overview.numbers["rate"].text() == "50%"
    stats.show_view(QUESTIONS)
    rates = [s.rate for s in stats.questions.model.rows]
    assert len(rates) == stats.exam.question_count and rates == sorted(rates)
    stats.show_view(RANKING)
    first, second = stats.ranking.model.rows
    assert (first.place, second.place) == (1, 2) and first.item.result.score == 10
    stats.show_section(ALL_EXAMS)
    assert stats.overall.isVisible() and not stats.exam_box.isVisible()
    assert stats.overall.numbers["done"].text() == "2/12"
    assert stats.overall.numbers["last"].text() == "1"
    stats.overall.exam_chosen.emit(stats.exam_id)
    assert stats.overview.isVisible()
    stats.show_view(OVERALL_RANKING)
    assert [r.place for r in stats.overall_ranking.model.rows] == [1, 2]
    stats.show_view(PEOPLE)
    assert len(stats.people.model.rows) == 12
    stats.search.setText("khong co ai")
    assert stats.people.stack.currentWidget() is stats.people.empty
    stats.search.clear()
    for column in range(1, 8):
        for view in (stats.people, stats.ranking, stats.overall_ranking):
            view.sort_by(column)
            view.sort_by(column)
    asked = []
    monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: asked.append(a[2]) and False)
    stats.save_report(tmp_path / "b.xlsx")
    assert asked == ["Đã lưu báo cáo"] and (tmp_path / "b.xlsx").exists()


def test_settings_marks_apply_to_new_exams_only(graded):
    page = graded.settings
    graded.show_page(page)
    page.steppers["good"].set_value(9)
    assert page.marks_error.text() and not page.marks_button.isEnabled()
    page.steppers["excellent"].set_value(9.5)
    assert not page.marks_error.text()
    page.save_marks()
    assert page.exams.thresholds().text() == "19/2,9,5"
    assert page.exams.exams()[0].thresholds.text() == "8,7,5"
    page.unit.setText("  Đại đội   giả ")
    page.save_unit()
    assert graded.db.get_setting("exam_unit") == "Đại đội giả"


def test_settings_backup_and_restore(graded, tmp_path, monkeypatch):
    page = graded.settings
    graded.show_page(page)
    shown = []
    monkeypatch.setattr(dialogs, "inform", lambda *a, **k: shown.append(a[2]))
    monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: True)
    page.save_to(tmp_path / "luu.zip")
    graded.soldiers.repo.delete([s.id for s in graded.soldiers.repo.soldiers()])
    page.restore_from(tmp_path / "luu.zip")
    assert shown == ["Đã sao lưu", "Đã phục hồi dữ liệu"]
    assert graded.soldiers.repo.count() == 12
    page.restore_from(tmp_path / "khong-co.zip")
    assert shown[-1] == "Không phục hồi được"


# --- Tạo câu hỏi từ PDF ---


def test_pdf_page_reads_edits_and_saves(window, tmp_path, monkeypatch):
    path = tmp_path / "bai.pdf"
    write_lecture(path)
    page = window.pdf
    window.show_page(page)
    loop = QEventLoop()
    page.start(path)
    page._job.finished.connect(loop.quit)
    QTimer.singleShot(20_000, loop.quit)
    loop.exec()
    QApplication.processEvents()
    assert page.pages.currentWidget() is page.review
    total = len(page._drafts)
    assert len(page.delegate.checked) == 3  # các câu soạn sẵn có đáp án
    page.save()
    assert window.questions.repo.count() == 0  # chưa chọn chủ đề
    page.topic.hidePopup()
    page.topic.setCurrentIndex(6)
    page.toggle(4)
    dialog = DraftDialog(page, page.repo, page.current, page.topic.currentText())
    dialog.content.setPlainText("Câu đã sửa?")
    dialog.save()
    assert dialog.result_item.content == "Câu đã sửa?" and dialog.result_item.topic
    PageDialog(page, path, 2).deleteLater()
    monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: False)
    page.save()
    saved = window.questions.repo.questions()
    assert len(saved) == 4 and {q.topic for q in saved} == {"Quân khu 3"}
    assert not any(q.approved for q in saved)
    assert len(page._drafts) == total - 4 and not page.save_button.isEnabled()
    page.show_lecture(page.lecture)  # mở lại tệp: câu đã lưu không hiện nữa
    assert len(page._drafts) == total - 4


def test_pdf_page_reports_bad_file(window, tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr(dialogs, "inform", lambda *a, **k: shown.append(a[2]))
    page = window.pdf
    window.show_page(page)
    page.start(tmp_path / "khong-co.pdf")
    loop = QEventLoop()
    page._job.finished.connect(loop.quit)
    QTimer.singleShot(10_000, loop.quit)
    loop.exec()
    QApplication.processEvents()
    assert shown == ["Không đọc được tài liệu"]
    assert page.pages.currentWidget() is page.empty and page.pick_button.isEnabled()
