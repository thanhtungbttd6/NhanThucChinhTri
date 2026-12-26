"""Vào lại chức năng thì về mặc định, rời trang khi đang làm dở thì hỏi."""

from fractions import Fraction

import pytest
from PySide6.QtCore import QEventLoop, Qt, QThread
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.core.grading import GOOD
from app.demo.lecture import write_pdf
from app.importers.lecture_file import read_lecture
from app.ui import dialogs
from app.ui.pages import scan as scan_module
from app.ui.pages.scan import ScanJob
from app.ui.pages.stats import PEOPLE
from app.ui.widgets import PageHeader


@pytest.fixture
def answers(monkeypatch):
    """Câu trả lời cho các hộp hỏi, mặc định là đồng ý. `asked` là tiêu đề đã hiện."""

    class Answers:
        asked: list[str] = []
        reply = True

    result = Answers()
    result.asked = []

    def confirm(parent, kind, title, *rest):
        result.asked.append(title)
        return result.reply

    monkeypatch.setattr(dialogs, "confirm", confirm)
    return result


def home(window):
    window.stack.currentWidget().findChild(PageHeader).back_button.click()


def reopen(window, key):
    home(window)
    assert window.stack.currentWidget() is window.home
    window.open_feature(key)


def test_soldier_list_goes_back_to_default(window, page, answers):
    page._sort_by(1)
    page.table.setColumnWidth(2, 300)
    page.unit_box.setCurrentIndex(1)
    page.search.setText("binh")
    page.table.selectRow(0)
    reopen(window, "soldiers")
    assert page.search.text() == "" and page.unit_box.currentIndex() == 0
    assert [s.full_name for s in page.model.rows] == ["Đỗ An", "Lê Văn Bình"]
    assert not page.table.selected() and page.table.columnWidth(2) != 300
    assert page.table.horizontalHeader().sortIndicatorOrder() == Qt.SortOrder.AscendingOrder
    assert not answers.asked


def test_other_lists_go_back_to_default(window, stats, answers):
    window.open_feature("questions")
    bank = window.questions
    expected = [q.id for q in bank.model.rows]
    bank.select_topic(bank.repo.topics()[2].id)
    bank.level_box.setCurrentIndex(2)
    bank._sort_by(3)
    reopen(window, "questions")
    assert [q.id for q in bank.model.rows] == expected and not bank.criteria().active

    window.open_feature("exam")
    window.exams.search.setText("không có")
    window.exams._sort_by(1)
    reopen(window, "exam")
    assert len(window.exams.model.rows) == 1 and window.exams._sort == ("date", True)

    window.open_feature("scan")
    window.scan._toggle_filter("absent")
    window.scan._sort_by(5)
    window.scan.search.setText("1")
    reopen(window, "scan")
    assert window.scan._filter is None and len(window.scan.model.rows) == 12
    assert [r.number for r in window.scan.model.rows] == list(range(1, 13))
    assert not answers.asked


def test_stats_and_scan_reopen_at_newest_exam(window, stats, editor, answers):
    first = stats.exam_id
    window.show_page(editor)
    editor.info.name.setText("Đợt sau")
    answers.reply = False  # chưa tải tệp in
    editor.create()
    window.open_feature("scan")
    newest = window.scan.exam_id
    assert newest != first
    window.scan.repo.save(window.scan._all[0].id, window.scan.repo.key(window.scan._all[0].id))
    window._grade_exam(first)  # mở từ danh sách đợt thì đúng đợt đã bấm
    assert window.scan.exam_id == first
    reopen(window, "scan")
    assert window.scan.exam_id == newest

    window.open_feature("stats")
    stats.select_exam(first)
    stats.show_view(PEOPLE)
    stats.search.setText("1")
    stats.people.sort_by(2)
    reopen(window, "stats")
    assert stats.exam_id == newest and stats.tabs.checkedId() == 0
    assert stats.search.text() == "" and stats.people._sort == ("name", False)


def test_unfinished_exam_asks_before_leaving(window, editor, answers):
    window._escape()  # chưa đổi gì thì không hỏi
    assert window.stack.currentWidget() is window.exams and not answers.asked
    window.show_page(editor)
    editor.info.questions.set_value(20)
    editor.people.toggle_row(0)
    editor.people._sort_by(2)
    answers.reply = False
    home(window)
    assert window.stack.currentWidget() is editor and answers.asked == ["Bỏ đợt đang tạo?"]
    answers.reply = True
    home(window)
    window.show_page(editor)
    assert editor.info.questions.value() == 30 and len(editor.people.delegate.checked) == 12
    assert editor.people._sort == ("sub_unit", False)


def test_visiting_the_bank_returns_to_the_unfinished_exam(window, editor, answers):
    editor.info.name.setText("Đợt thử")
    editor.go(2)
    editor.open_questions.emit()
    back = window.questions.findChild(PageHeader).back_button
    assert window.stack.currentWidget() is window.questions and back.text() == "Đợt đang tạo"
    answers.reply = False
    window.close()
    assert window.isVisible() and answers.asked == ["Bỏ đợt đang tạo?"]
    back.click()
    assert window.stack.currentWidget() is editor and editor.info.name.text() == "Đợt thử"
    assert back.text() == "Trang chủ" and len(answers.asked) == 1
    answers.reply = True
    home(window)
    window.open_feature("questions")
    home(window)
    assert window.stack.currentWidget() is window.home


def test_unsaved_settings_ask_before_leaving(window, answers):
    window.open_feature("settings")
    settings = window.settings
    settings.steppers[GOOD].set_value(Fraction(15, 2))
    settings._marks_changed()
    settings.unit.setText("Đại đội giả")
    answers.reply = False
    window._escape()
    assert window.stack.currentWidget() is settings and len(answers.asked) == 1
    answers.reply = True
    reopen(window, "settings")
    assert settings.unit.text() == "" and settings.steppers[GOOD].value() == 7
    home(window)
    assert len(answers.asked) == 2


def test_chosen_drafts_ask_before_leaving(window, tmp_path, answers):
    path = tmp_path / "bai.pdf"
    write_pdf(path)
    window.open_feature("pdf")
    page = window.pdf
    page.show_lecture(read_lecture(path))
    assert page.delegate.checked
    answers.reply = False
    home(window)
    page.open_questions.emit()
    assert window.stack.currentWidget() is page and len(answers.asked) == 2
    answers.reply = True
    reopen(window, "pdf")
    assert page.pages.currentWidget() is page.empty and not page._drafts
    page.show_lecture(read_lecture(path))
    page.delegate.checked = set()
    home(window)
    assert len(answers.asked) == 3  # chưa chọn câu nào thì không hỏi


class SlowJob(ScanJob):
    def run(self) -> None:
        while not self.isInterruptionRequested():
            QThread.msleep(5)


def test_reading_photos_asks_before_leaving(window, scan, monkeypatch, answers, tmp_path):
    monkeypatch.setattr(scan_module, "ScanJob", SlowJob)
    summaries = []
    monkeypatch.setattr(scan, "_summary", lambda: summaries.append(1))
    scan.start([tmp_path / "a.jpg"])
    answers.reply = False
    home(window)
    assert scan.busy and window.stack.currentWidget() is scan
    answers.reply = True
    home(window)
    assert not scan.busy and summaries == [1]
    assert window.stack.currentWidget() is window.home
    QApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents)
    QTest.qWait(10)
    assert answers.asked == ["Dừng đọc ảnh phiếu?"] * 2


def test_enter_keeps_unfinished_work(window):
    dialog = dialogs.MessageDialog(window, "leave", "Bỏ?", "Chưa lưu.", "Bỏ", "Ở lại")
    dialog.show()
    QTest.keyClick(dialog, Qt.Key.Key_Return)
    assert dialog.result() == dialog.DialogCode.Rejected and not dialog.isVisible()
