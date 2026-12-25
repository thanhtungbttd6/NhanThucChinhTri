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
    ExamInput,
    Variant,
    even_shares,
    rebalance,
)
from app.core.grading import read_marks
from app.core.questions import APPROVED, LETTERS
from app.core.roster import SoldierInput
from app.data.database import Database
from app.data.exam_repository import ExamRepository
from app.data.question_repository import QuestionRepository
from app.data.result_repository import ResultRepository
from app.data.roster_repository import RosterRepository
from app.demo.lecture import write_docx, write_pdf
from app.demo.photos import answered_page, photograph, save
from app.importers.question_excel import sample_questions
from app.importers.soldier_excel import write_template
from app.sheet.reader import read_sheet

FOLDER, FILES = "du-lieu-mau", "tep-mau"
UNIT = "Đại đội mẫu"
UNIT_SIZES = (17, 17, 16)
FAMILY = "Nguyễn Trần Lê Phạm Hoàng Vũ Đặng Bùi Đỗ Hồ Ngô Dương".split()
MIDDLE = "Văn Đức Minh Quang Hữu Thanh Xuân Công".split()
GIVEN = (
    "An Bình Cường Dũng Đạt Giang Hải Hùng Khánh Long Nam Phong Quân Sơn Thắng Tuấn Vinh".split()
)
PLACES = ["Hà Nội", "Nghệ An", "Thanh Hóa", "Đà Nẵng", "Huế", "Đồng Nai", "Tây Ninh", "Cần Thơ"]
# Mỗi đợt cách nhau 3 tháng: số phút, số câu, số mã đề, số chủ đề, số người vắng.
_EXAMS = ((20, 20, 2, 5, 3), (30, 30, 4, 8, 1), (30, 30, 4, 6, 2), (45, 40, 6, 8, 2))
_PHOTOS = 6  # số phiếu của đợt mới nhất để dành cho người dùng tự nhập ảnh
_ODD_MARKS = "-*~"  # đợt mới nhất có ba phiếu cần xem lại: bỏ trống, tô hai ô, tô mờ
_UNIT_SKILL = (0.35, 0.0, -0.45)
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
    """Tạo mới toàn bộ dữ liệu mẫu trong `folder`. Chỉ thay thư mục cũ khi đã tạo xong."""
    folder = Path(folder)
    building = folder.with_name(folder.name + ".tam")
    shutil.rmtree(building, ignore_errors=True)
    (building / FILES).mkdir(parents=True)
    try:
        database = Database(building / "data.db")
        try:
            # Dữ liệu tạo lại được nên không cần chờ ghi đĩa sau từng bài.
            database.connection.execute("PRAGMA synchronous = OFF")
            _fill(database, building / FILES, progress)
        finally:
            database.close()
        old = folder.with_name(folder.name + ".cu")
        shutil.rmtree(old, ignore_errors=True)
        if folder.exists():
            folder.rename(old)
        building.rename(folder)
        shutil.rmtree(old, ignore_errors=True)
    finally:
        shutil.rmtree(building, ignore_errors=True)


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
    total = len(_EXAMS) * len(soldiers)
    for index, (minutes, count, codes, topic_count, absent) in enumerate(_EXAMS):
        day = _months_ago(3 * (len(_EXAMS) - 1 - index))
        chosen = [t.id for t in (topics[-topic_count:] if index % 2 else topics[:topic_count])]
        shares = even_shares(chosen)
        if index == 2:  # một đợt có tỷ lệ chủ đề không đều
            shares = rebalance({topic: 3 if n < 2 else 1 for n, topic in enumerate(chosen)})
        name = f"Kiểm tra nhận thức chính trị quý {(day.month + 2) // 3} năm {day.year}"
        exam_id = exams.create(
            ExamInput(name, UNIT, day, minutes, count, codes, shares, DEFAULT_LEVEL_SHARES),
            questions,
            soldiers,
            rng,
        )
        exam = next(e for e in exams.exams() if e.id == exam_id)
        variants = {v.code: v for v in exams.variants(exam_id)}
        copies = {
            row["id"]: row["question_id"]
            for row in database.query("SELECT id, question_id FROM exam_questions")
        }
        papers = exams.papers(exam_id)
        newest = index == len(_EXAMS) - 1
        away = rng.sample(range(len(papers)), absent + (_PHOTOS if newest else 0))
        photographed = away[absent:]
        odd = {}
        if newest:
            present = [n for n in range(len(papers)) if n not in away]
            odd = dict(zip(rng.sample(present, len(_ODD_MARKS)), _ODD_MARKS, strict=True))
        for position, paper in enumerate(papers):
            progress(index * len(soldiers) + position, total)
            skill = skills[paper.soldier_id] + _UNIT_GROWTH[place[paper.soldier_id]] * index
            answers = _answer(variants[paper.code], copies, hard, skill, rng)
            if position in away and position not in photographed:
                continue
            if newest:
                noise = np.random.default_rng(rng.getrandbits(32))
                if position in odd:
                    spot = rng.randrange(len(answers))
                    answers = answers[:spot] + odd[position] + answers[spot + 1 :]
                page = answered_page(exam, paper, answers, noise)
                if position in odd or position in photographed:
                    page = photograph(page, noise, rng.uniform(-5, 5))
                if position in photographed:
                    save(files / f"phieu-{paper.number:03d}.jpg", page)
                    continue
                scan = read_sheet(page)
                marks = read_marks(scan.fill[: exam.question_count])
                image = scan.jpeg()
                results.save(paper.id, marks.answers, marks.doubts, not marks.doubts, image)
            else:
                results.save(paper.id, answers)
    write_docx(files / "Bài giảng mẫu.docx")
    write_pdf(files / "Bài giảng mẫu.pdf")
    write_people(files / "Danh sách mẫu.xlsx", 20, seed=1)
    progress(total, total)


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
