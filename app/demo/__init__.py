"""Dữ liệu mẫu để xem thử phần mềm: nằm trong thư mục riêng, không lẫn vào dữ liệu thật.

Tên người, bài làm và điểm đều sinh ngẫu nhiên. Câu hỏi là bộ câu mẫu đi kèm, giữ nguyên nội dung.
"""

import math
import random
import shutil
from collections.abc import Callable
from datetime import date
from pathlib import Path

import numpy as np
from openpyxl import load_workbook

from app.core.exams import (
    DEFAULT_LEVEL_SHARES,
    Exam,
    ExamInput,
    Variant,
    even_shares,
    rebalance,
)
from app.core.questions import APPROVED, LETTERS
from app.core.roster import SoldierInput
from app.data.database import Database
from app.data.exam_repository import ExamRepository
from app.data.question_repository import QuestionRepository
from app.data.result_repository import ResultRepository
from app.data.roster_repository import RosterRepository
from app.demo.lecture import write_docx, write_pdf
from app.demo.photos import BLUE_PEN, PENCIL, answered_page, answered_photo, save
from app.importers.question_excel import sample_questions
from app.importers.soldier_excel import write_template
from app.paths import ROOT
from app.sheet import render
from app.sheet.reader import read_sheet

FOLDER, FILES = "du-lieu-mau", "tep-mau"
PHOTOS = "Ảnh phiếu chờ chấm"  # thư mục con của FILES
UNIT = "Đại đội mẫu"
UNIT_SIZES = (14, 13, 13)
FAMILY = "Nguyễn Trần Lê Phạm Hoàng Vũ Đặng Bùi Đỗ Hồ Ngô Dương".split()
MIDDLE = "Văn Đức Minh Quang Hữu Thanh Xuân Công".split()
GIVEN = (
    "An Bình Cường Dũng Đạt Giang Hải Hùng Khánh Long Nam Phong Quân Sơn Thắng Tuấn Vinh".split()
)
PLACES = ["Hà Nội", "Nghệ An", "Thanh Hóa", "Đà Nẵng", "Huế", "Đồng Nai", "Tây Ninh", "Cần Thơ"]
# Các đợt đã chấm đủ người, cách nhau 3 tháng: số phút, số câu, số mã đề, số chủ đề.
_EXAMS = ((20, 20, 2, 5), (30, 30, 4, 8), (30, 30, 4, 6), (45, 40, 6, 8))
# Đợt chưa chấm để tự thử: số phút, số câu, số mã đề, số chủ đề và phiếu của từng người.
_WAITING = (20, 20, 3, 8)
# (đuôi tệp ảnh, màu mực, cách tô một câu bất kỳ: rõ ràng, bỏ trống hoặc tô hai ô)
_SHEETS = (
    (".jpg", PENCIL, ""),
    (".jpg", BLUE_PEN, ""),
    (".png", BLUE_PEN, "-"),
    (".jpg", PENCIL, "*"),
    (".png", BLUE_PEN, ""),
)
VERSION = "2"  # đổi khi nội dung dữ liệu mẫu đổi, để bản cũ trên máy được tạo lại
_VERSION_FILE = "phien-ban.txt"
BUNDLED = ROOT / FOLDER  # bộ dữ liệu mẫu đã tạo sẵn, chỉ có trong bản đóng gói
_UNIT_SKILL = (0.3, 0.0, -0.35)
_UNIT_GROWTH = (0.12, 0.2, 0.42)  # trung đội sau tiến bộ nhanh hơn qua từng đợt

Progress = Callable[[int, int], None]


def people(count: int, seed: int, squad_size: int = 10) -> list[tuple]:
    """(họ tên, cấp bậc, chức vụ, quê quán, tiểu đội), toàn bộ là dữ liệu ngẫu nhiên."""
    rng = random.Random(seed)
    names: set[str] = set()
    while len(names) < count:
        names.add(" ".join(map(rng.choice, (FAMILY, MIDDLE, GIVEN))))
    rows = []
    for index, name in enumerate(rng.sample(sorted(names), count)):
        leader = index % squad_size == 0
        rank = rng.choice(["Hạ sĩ", "Trung sĩ"] if leader else ["Binh nhì", "Binh nhất"])
        position = "Tiểu đội trưởng" if leader else "Chiến sĩ"
        squad = f"Tiểu đội {index // squad_size + 1}"
        rows.append((name, rank, position, rng.choice(PLACES), squad))
    return rows


def write_people(path: Path, count: int, seed: int) -> None:
    """Danh sách giả đúng biểu mẫu Excel của phần mềm."""
    write_template(path)
    book = load_workbook(path)
    for row, person in enumerate(people(count, seed), start=5):
        for column, value in enumerate(person, start=2):
            book.active.cell(row, column, value)
    book.active["A2"] = "DỮ LIỆU GIẢ, chỉ dùng để thử phần mềm"
    book.save(path)


def create_demo(folder: Path, progress: Progress = lambda *_: None) -> None:
    """Tạo mới toàn bộ dữ liệu mẫu trong `folder`. Chỉ thay thư mục cũ khi đã tạo xong.

    Bản đóng gói có sẵn một bộ thì chép ra dùng ngay.
    """
    folder = Path(folder)
    building = folder.with_name(folder.name + ".tam")
    shutil.rmtree(building, ignore_errors=True)
    try:
        if is_current(BUNDLED) and folder != BUNDLED:
            shutil.copytree(BUNDLED, building)
        else:
            _build(building, progress)
        old = folder.with_name(folder.name + ".cu")
        shutil.rmtree(old, ignore_errors=True)
        if folder.exists():
            folder.rename(old)
        building.rename(folder)
        shutil.rmtree(old, ignore_errors=True)
    finally:
        shutil.rmtree(building, ignore_errors=True)


def is_current(folder: Path) -> bool:
    """Thư mục đã có bộ dữ liệu mẫu đúng phiên bản này."""
    try:
        version = (Path(folder) / _VERSION_FILE).read_text(encoding="utf-8")
    except OSError:
        return False
    return version == VERSION and (Path(folder) / "data.db").exists()


def _build(folder: Path, progress: Progress) -> None:
    (folder / FILES).mkdir(parents=True)
    database = Database(folder / "data.db")
    try:
        # Dữ liệu tạo lại được nên không cần chờ ghi đĩa sau từng bài.
        database.connection.execute("PRAGMA synchronous = OFF")
        _fill(database, folder / FILES, progress)
    finally:
        database.close()
    (folder / _VERSION_FILE).write_text(VERSION, encoding="utf-8")


def _months_ago(months: int) -> date:
    today = date.today()
    year, month = divmod(today.year * 12 + today.month - 1 - months, 12)
    return date(year, month + 1, min(today.day, 28) if months else today.day)


def _fill(database: Database, files: Path, progress: Progress) -> None:
    rng = random.Random(395)
    roster, bank = RosterRepository(database), QuestionRepository(database)
    exams, results = ExamRepository(database), ResultRepository(database)
    rows = people(sum(UNIT_SIZES), seed=50, squad_size=6)
    for unit, size in zip(roster.sub_units(), UNIT_SIZES, strict=True):
        roster.add_many(unit.id, [SoldierInput(*row) for row in rows[:size]])
        rows = rows[size:]
    bank.add_missing(sample_questions())
    bank.set_status([q.id for q in bank.questions()], APPROVED)
    database.set_setting("exam_unit", UNIT)

    soldiers, questions, topics = roster.soldiers(), bank.questions(), bank.topics()
    units = [unit.id for unit in roster.sub_units()]
    place = {s.id: units.index(s.sub_unit_id) for s in soldiers}
    skills = {s.id: rng.gauss(0.75, 0.85) + _UNIT_SKILL[place[s.id]] for s in soldiers}
    hard = {q.id: rng.gauss((-0.5, 0.0, 0.6)[q.level - 1], 0.8) for q in questions}
    total = len(_EXAMS) * len(soldiers) + len(_SHEETS)

    def new_exam(name: str, day: date, setup: tuple, shares: dict, joining: list) -> Exam:
        minutes, count, codes, _ = setup
        item = ExamInput(name, UNIT, day, minutes, count, codes, shares, DEFAULT_LEVEL_SHARES)
        exam_id = exams.create(item, questions, joining, rng)
        return next(e for e in exams.exams() if e.id == exam_id)

    def answers_of(exam: Exam, growth: int):
        """Từng bài của đợt kèm chuỗi trả lời ngẫu nhiên theo sức học của người đó."""
        variants = {v.code: v for v in exams.variants(exam.id)}
        copies = {
            row["id"]: row["question_id"]
            for row in database.query(
                "SELECT id, question_id FROM exam_questions WHERE exam_id = ?", (exam.id,)
            )
        }
        for paper in exams.papers(exam.id):
            unit = place[paper.soldier_id]
            skill = skills[paper.soldier_id] + _UNIT_GROWTH[unit] * growth
            yield paper, _answer(variants[paper.code], copies, hard, skill, rng)

    for index, setup in enumerate(_EXAMS):
        day = _months_ago(3 * (len(_EXAMS) - index))
        chosen = [t.id for t in (topics[-setup[3] :] if index % 2 else topics[: setup[3]])]
        shares = even_shares(chosen)
        if index == 2:  # một đợt có tỷ lệ chủ đề không đều
            shares = rebalance({topic: 3 if n < 2 else 1 for n, topic in enumerate(chosen)})
        name = f"Kiểm tra nhận thức chính trị quý {(day.month + 2) // 3} năm {day.year}"
        exam = new_exam(name, day, setup, shares, soldiers)
        for position, (paper, answers) in enumerate(answers_of(exam, index)):
            progress(index * len(soldiers) + position, total)
            image = None
            if index == len(_EXAMS) - 1:  # đợt gần nhất có cả ảnh phiếu để xem lại
                noise = np.random.default_rng(rng.getrandbits(32))
                ink = BLUE_PEN if position % 3 == 0 else PENCIL
                image = read_sheet(answered_page(exam, paper, answers, noise, ink)).jpeg()
            results.save(paper.id, answers, image=image)

    today = date.today()
    shares = even_shares([t.id for t in topics[: _WAITING[3]]])
    few = [s for n, s in enumerate(soldiers) if n % (len(soldiers) // len(_SHEETS)) == 0]
    name = f"Kiểm tra bổ sung tháng {today.month} năm {today.year}"
    exam = new_exam(name, today, _WAITING, shares, few)
    photos = files / PHOTOS
    photos.mkdir()
    for sheet, (paper, answers) in zip(_SHEETS, answers_of(exam, len(_EXAMS)), strict=True):
        progress(total - len(_SHEETS) + paper.number - 1, total)
        suffix, ink, odd = sheet
        if odd:
            spot = rng.randrange(len(answers))
            answers = answers[:spot] + odd + answers[spot + 1 :]
        noise = np.random.default_rng(rng.getrandbits(32))
        photo = answered_photo(exam, paper, answers, noise, rng.uniform(-5, 5), ink)
        save(photos / f"Phiếu {paper.number:03d}{suffix}", photo)
    _write_prints(files, exam, exams)
    write_docx(files / "Bài giảng mẫu.docx")
    write_pdf(files / "Bài giảng mẫu.pdf")
    write_people(files / "Danh sách mẫu.xlsx", 20, seed=1)
    progress(total, total)


def _write_prints(files: Path, exam: Exam, exams: ExamRepository) -> None:
    """Đề, phiếu của một người và đáp án của đợt chưa chấm, đúng như tệp phần mềm in ra."""
    variants, papers = exams.variants(exam.id), exams.papers(exam.id)
    for name, pages in (
        ("Đề kiểm tra", lambda c: render.variant_pages(c, exam, variants, False)),
        ("Phiếu trả lời của một người", lambda c: render.sheets_pages(c, exam, papers[:1])),
        ("Đáp án cho cán bộ", lambda c: render.answer_pages(c, exam, variants)),
    ):
        render.write_pdf(files / f"{name}.pdf", f"{exam.name} - {name}", pages)


def _answer(
    variant: Variant, copies: dict[int, int], hard: dict[int, float], skill: float, rng
) -> str:
    """Bài làm theo chữ cái in trên phiếu. Câu khó dễ sai hơn, người làm sai hay chọn cùng một ô."""
    answers = []
    for item in variant.items:
        question = copies[item.question.id]
        if rng.random() < 1 / (1 + math.exp(hard[question] - skill)):
            answers.append(item.answer)
            continue
        wrong = [letter for letter in LETTERS if letter != item.question.answer]
        weights = [6 if n == question % 3 else 2 for n in range(3)]
        answers.append(LETTERS[item.order.index(rng.choices(wrong, weights)[0])])
    return "".join(answers)
