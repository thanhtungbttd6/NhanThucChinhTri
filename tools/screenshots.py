"""Chụp các màn hình với dữ liệu giả để xem lại giao diện.

Chạy: python tools/screenshots.py THƯ_MỤC [rộng cao tỷ_lệ]
"""

import os
import sys
import tempfile
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
out = Path(sys.argv[1])
width, height, scale = (sys.argv[2:5] + ["1366", "728", "1"][len(sys.argv[2:5]) :])[:3]
os.environ["QT_SCALE_FACTOR"] = scale

import numpy as np  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QScrollArea  # noqa: E402

from app.core.grading import read_marks  # noqa: E402
from app.core.questions import APPROVED  # noqa: E402
from app.core.roster import SoldierInput  # noqa: E402
from app.data.database import Database  # noqa: E402
from app.demo import FILES, create_demo, people  # noqa: E402
from app.demo.lecture import write_pdf as write_lecture  # noqa: E402
from app.demo.photos import answered_photo  # noqa: E402
from app.importers.lecture_file import read_lecture  # noqa: E402
from app.importers.question_excel import QuestionRow, sample_questions  # noqa: E402
from app.sheet.reader import load_pages, read_sheet  # noqa: E402
from app.ui import dialogs, sound, theme  # noqa: E402
from app.ui.activation import ActivationWindow  # noqa: E402
from app.ui.pages.exam_dialogs import ExamViewDialog, ExportDialog  # noqa: E402
from app.ui.pages.pdf import DraftDialog, PageDialog, PassageDialog  # noqa: E402
from app.ui.pages.question_dialogs import (  # noqa: E402
    QuestionDialog,
    QuestionImportDialog,
    QuestionViewDialog,
    TopicsDialog,
)
from app.ui.pages.scan_dialogs import AssignDialog, ResultDialog  # noqa: E402
from app.ui.pages.soldier_dialogs import ImportDialog, SoldierDialog, SubUnitsDialog  # noqa: E402
from app.ui.pages.stats import (  # noqa: E402
    OVERALL,
    OVERALL_RANKING,
    PEOPLE,
    QUESTIONS,
    RANKING,
)
from app.ui.pages.stats_dialogs import PersonDialog, QuestionStatDialog  # noqa: E402
from app.ui.session import DemoDialog  # noqa: E402
from app.ui.window import MainWindow  # noqa: E402

app = QApplication([])
theme.apply(app)
out.mkdir(parents=True, exist_ok=True)
folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
database = Database(Path(folder.name) / "data.db")
window = MainWindow(database)
sound.set_enabled(False)
window.resize(int(width), int(height))
window.show()


def shot(name: str, overlay=None) -> None:
    QTest.qWait(500)
    image = window.grab()
    if overlay:
        painter = QPainter(image)
        overlay.render(painter, QPoint(0, 0), renderFlags=overlay.RenderFlag.DrawChildren)
        painter.end()
    image.save(str(out / f"{name}.png"))


def dialog_shot(name: str, dialog) -> None:
    dialog.show()
    shot(name, dialog)
    dialog.close()


shot("1-chao")
window.show_page(window.home)
shot("2-trang-chu-trong")
page = window.soldiers
window.show_page(page)
shot("3-danh-sach-trong")
for unit, seed in zip(page.repo.sub_units(), (2, 3, 4), strict=True):
    page.repo.add_many(
        unit.id,
        [SoldierInput(n, r, p, h, s) for n, r, p, h, s in people(28, seed)],
    )
page.reload()
shot("4-danh-sach")
page.table.selectRow(1)
page.table.selectionModel().select(
    page.model.index(3, 0),
    page.table.selectionModel().SelectionFlag.Select
    | page.table.selectionModel().SelectionFlag.Rows,
)
page.search.setText("hải")
page.table.selectAll()
shot("5-tim-kiem")
page.clear_filters()
dialogs.toast(window, "Đã thêm Nguyễn Văn An")
shot("6-thong-bao")
dialog_shot("7-sua", SoldierDialog(page, page.repo, page._all, page.model.rows[0], None))
invalid = SoldierDialog(page, page.repo, page._all, None, None)
invalid.save()
dialog_shot("8-them-loi", invalid)
dialog_shot("9-don-vi", SubUnitsDialog(page, page.repo))
importer = ImportDialog(page, page.repo, page.repo.sub_units()[0].id)
importer.load(ROOT / "samples" / "danh-sach-chien-si-gia.xlsx")
importer.model.rows[2].errors.append("Thiếu họ và tên")
importer.model.rows[4].warnings.append("Trùng họ tên, khác quê quán")
importer._refresh()
dialog_shot("10-nhap-excel", importer)
for index, (kind, title, text, accept, cancel) in enumerate(
    (
        ("delete", "Xóa chiến sĩ này?", "Hồ sơ đã xóa không khôi phục được.", "Xóa", "Hủy"),
        ("success", "Nhập danh sách thành công", "Đã thêm 30 chiến sĩ.", "Đã hiểu", ""),
        ("error", "Chưa đọc được danh sách", "Tệp hỏng hoặc có mật khẩu.", "Đã hiểu", ""),
        ("warning", "Trùng họ tên", "Trung đội 1 đã có Lê An.", "Vẫn lưu", "Xem lại"),
    )
):
    dialog_shot(
        f"11-hop-thoai-{index}", dialogs.MessageDialog(window, kind, title, text, accept, cancel)
    )

page = window.questions
window.show_page(page)
shot("20-ngan-hang-trong")
page.repo.add_missing(sample_questions())
page.reload()
page.repo.set_status([q.id for q in page.model.rows[:4]], APPROVED)
page.reload()
shot("21-ngan-hang")
page.select_topic(page.repo.topics()[7].id)
page.table.selectRow(2)
shot("22-loc-chu-de")
page.clear_filters()
page.search.setText("dan van")
page.table.selectAll()
shot("23-tim-kiem")
page.clear_filters()
dialog_shot("24-xem", QuestionViewDialog(page, page.repo, page.model.rows, 180))
dialog_shot("25-sua", QuestionDialog(page, page.repo, page._all, page.model.rows[0]))
invalid = QuestionDialog(page, page.repo, page._all, None)
invalid.save()
dialog_shot("26-them-loi", invalid)
dialog_shot("27-chu-de", TopicsDialog(page, page.repo))
importer = QuestionImportDialog(page, page.repo)
questions = [QuestionRow(5 + i, item, [], []) for i, item in enumerate(sample_questions()[::40])]
questions[2].errors.append("Thiếu đáp án đúng")
questions[4].warnings.append("Thiếu nguồn")
importer._path = Path("Cau hoi.xlsx")
importer.model.set_rows(questions)
importer._refresh()
dialog_shot("28-nhap-excel", importer)

page = window.exams
window.show_page(page)
shot("30-dot-trong")
editor = window.exam_editor
window.show_page(editor)
editor.info.name.setText("Kiểm tra nhận thức chính trị quý IV")
editor.info.unit.setText("Đại đội giả, Tiểu đoàn giả")
shot("31-buoc-1")
editor.go(1)
editor.people.uncheck_shown()
editor.people._toggle_unit(window.soldiers.repo.sub_units()[0].id, True)
editor.people.toggle_row(30)
shot("32-buoc-2")
editor.go(2)
shot("33-buoc-3-thieu-cau")
bank = window.questions.repo
bank.set_status([q.id for q in bank.questions()], APPROVED)
editor.on_show()
shot("34-buoc-3")
editor.structure.rows[1].share.set_value(30)
shot("35-buoc-3-sai-tong")
editor.structure.split_evenly()
items = [
    ("Kiểm tra nhận thức chính trị quý II", 45, 90),
    ("Kiểm tra nhận thức chính trị quý III", 30, 45),
]
for name, minutes, days in items:
    item = replace(
        editor.exam_input(),
        name=name,
        minutes=minutes,
        exam_date=date.today() - timedelta(days=days),
    )
    page.repo.create(item, bank.questions(), window.soldiers.repo.soldiers())
page.repo.create(editor.exam_input(), bank.questions(), editor.people.chosen())
window.show_page(page)
shot("36-cac-dot")
exam = page.model.rows[0]
dialog_shot("37-chi-tiet", ExamViewDialog(page, page.repo, exam))
dialog_shot(
    "38-tai-tep", ExportDialog(page, exam, page.repo.variants(exam.id), page.repo.papers(exam.id))
)

rng = np.random.default_rng(7)
page = window.scan
window.show_page(page, exam_id=exam.id)
shot("40-cham-phieu-trong")
for paper in page.exams.papers(exam.id)[:24]:
    key, skill = page.repo.key(paper.id), rng.uniform(0.4, 1.1)
    answers = [k if rng.random() < skill else str(rng.choice(list("ABCD"))) for k in key]
    if paper.number % 6 == 1:
        answers[3], answers[11], answers[24] = "-*~"
    photo = answered_photo(exam, paper, "".join(answers), rng, rng.uniform(-6, 6))
    scan = read_sheet(photo)
    marks = read_marks(scan.fill[: exam.question_count])
    page.repo.save(paper.id, marks.answers, marks.doubts, not marks.doubts, scan.jpeg())
page.reload()
shot("41-cham-phieu")
page._toggle_filter("good")
shot("42-loc-kha")
page._toggle_filter("good")
review = [r for r in page._all if r.status == "review"]
dialog_shot("43-xem-lai", ResultDialog(page, page.repo, page.exam, review, 0))
dialog_shot("44-nhap-tay", ResultDialog(page, page.repo, page.exam, page._all, 26))
dialog_shot("45-chon-nguoi", AssignDialog(page, "IMG_0012.jpg", scan.image, page.exam, page._all))
page.progress.setRange(0, 30)
page._set_busy(True)
page._advance(12)
shot("46-dang-doc")
page._set_busy(False)
rng = np.random.default_rng(3)
for older in page._exams[1:]:
    for paper in page.exams.papers(older.id)[:-4]:
        key, skill = page.repo.key(paper.id), rng.uniform(0.35, 1.05)
        answers = [k if rng.random() < skill else str(rng.choice(list("ABCD"))) for k in key]
        page.repo.save(paper.id, "".join(answers))
page = window.stats
window.show_page(page)
shot("50-thong-ke")
page.select_exam(page._exams[-1].id)
page.overview.verticalScrollBar().setValue(10_000)
shot("51-thong-ke-cuoi-trang")
page.show_view(QUESTIONS)
shot("52-cau-hay-sai")
page.show_view(PEOPLE)
shot("53-tung-nguoi")
dialog_shot("54-lich-su", PersonDialog(page, page.people.model.rows[0]))
dialog_shot("55-lua-chon", QuestionStatDialog(page, page.questions.model.rows[0]))
page = window.settings
window.show_page(page)
shot("60-cai-dat")
page.steppers["good"].set_value(9)
shot("61-cai-dat-loi")
page = window.pdf
window.show_page(page)
shot("70-pdf-trong")
lecture = Path(folder.name) / "bai-giang-gia.pdf"
write_lecture(lecture)
page.show_lecture(read_lecture(lecture))
page.table.selectRow(5)
shot("71-pdf-goi-y")
dialog_shot("72-pdf-trang-nguon", PageDialog(page, lecture, 1))
dialog_shot("73-pdf-sua", DraftDialog(page, page.repo, page.current, ""))
window.show_page(window.home)
window.home.cards["soldiers"].setFocus(Qt.FocusReason.TabFocusReason)
shot("12-trang-chu")
database.close()

demo = Path(folder.name) / "mau"
create_demo(demo)
database = Database(demo / "data.db")
window.force_close()
window = MainWindow(database, demo=True)
window.resize(int(width), int(height))
window.show()
window.show_page(window.home)
shot("80-mau-trang-chu")
for number, page in enumerate(
    (window.soldiers, window.questions, window.exams, window.scan, window.stats, window.settings),
    start=81,
):
    window.show_page(page)
    shot(f"{number}-mau")
window.settings.findChild(QScrollArea).verticalScrollBar().setValue(10_000)
shot("87-mau-cai-dat-cuoi")
window.show_page(window.stats)
window.stats.show_view(PEOPLE)
dialog_shot("88-mau-lich-su", PersonDialog(window.stats, window.stats.people.model.rows[0]))
for name, view in (
    ("95-xep-hang", RANKING),
    ("96-tong-quan-chung", OVERALL),
    ("98-xep-hang-chung", OVERALL_RANKING),
):
    window.stats.show_view(view)
    shot(name)
window.stats.show_view(OVERALL)
window.stats.overall.verticalScrollBar().setValue(10_000)
shot("97-tong-quan-chung-cuoi")

page = window.scan
window.show_page(page)
for path in sorted((demo / FILES).rglob("Phiếu 0*")):
    (image,) = load_pages(path)
    scan = read_sheet(image)
    _, owner = page.repo.find(scan.code)
    marks = read_marks(scan.fill[: page.exam.question_count])
    page.repo.save(owner.id, marks.answers, marks.doubts, False, scan.jpeg())
page.reload()
shot("99-cho-duyet")
approval = ResultDialog(page, page.repo, page.exam, page._all, 0, approving=True)
approval.show()
approval.confirm()
approval.confirm()
dialog_shot("100-duyet-phieu", approval)
activation = ActivationWindow("4C4C4544-0051-3510-8052-B4C04F4A3732", lambda key: False, None)
activation.resize(int(width), int(height))
activation.show()
activation.key.setPlainText("ABCDEF-GHIJKL")
activation.activate()
shot("101-kich-hoat", activation)
page = window.pdf
window.show_page(page)
page.show_lecture(read_lecture(ROOT / "samples" / "bai-giang-gia.doc"))
page.table.selectRow(6)
shot("89-word-goi-y")
dialog_shot("90-word-cho-nguon", PassageDialog(page, page.lecture, page.current))
dialog_shot(
    "91-bao-loi",
    dialogs.MessageDialog(
        window,
        "error",
        "Có lỗi xảy ra",
        "Dữ liệu đã lưu vẫn còn nguyên. Chi tiết lỗi được ghi trong:\n"
        r"C:\Users\nguoidung\AppData\Local\NhanThucChinhTri\app.log",
        "Đã hiểu",
    ),
)
window.show_page(window.exam_editor)
window.exam_editor.info.name.setText("Kiểm tra nhận thức chính trị quý I")
dialog_shot(
    "93-bo-dot-dang-tao",
    dialogs.MessageDialog(
        window,
        "leave",
        "Bỏ đợt đang tạo?",
        "Các lựa chọn của đợt này chưa được lưu.",
        "Bỏ đợt này",
        "Tạo tiếp",
    ),
)
window.exam_editor.open_soldiers.emit()
shot("94-ghe-danh-sach")
window.show_page(window.home)
dialog_shot("92-dang-tao-mau", DemoDialog(window, demo))
database.close()
