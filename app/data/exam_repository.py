"""Truy vấn đợt kiểm tra, mã đề và bài của từng người."""

import random
import secrets
from collections import defaultdict
from collections.abc import Sequence
from datetime import date

from app.core.exams import (
    Exam,
    ExamInput,
    ExamQuestion,
    Paper,
    Variant,
    VariantItem,
    assign_codes,
    count_stock,
    draw_questions,
    make_plan,
    shuffle_variant,
    variant_codes,
)
from app.core.grading import Thresholds
from app.core.questions import OPTION_FIELDS, Question
from app.core.roster import Soldier
from app.core.vietnamese import normalize_text
from app.data.database import Database

_UID_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # bỏ I, O, 0, 1 vì dễ đọc nhầm


class ExamRepository:
    def __init__(self, database: Database):
        self.db = database

    def exams(self) -> list[Exam]:
        rows = self.db.query(
            """
            SELECT e.id, e.uid, e.name, e.unit, e.exam_date, e.minutes, e.question_count,
                   e.thresholds, e.closed,
                   (SELECT COUNT(*) FROM exam_variants v WHERE v.exam_id = e.id) AS variant_count,
                   (SELECT COUNT(*) FROM exam_papers p WHERE p.exam_id = e.id) AS participant_count,
                   (SELECT COUNT(*) FROM exam_papers p JOIN results r ON r.paper_id = p.id
                    WHERE p.exam_id = e.id AND r.confirmed = 1) AS graded_count
            FROM exams e ORDER BY e.exam_date DESC, e.id DESC
            """
        )
        return [
            Exam(
                **{
                    **row,
                    "exam_date": date.fromisoformat(row["exam_date"]),
                    "thresholds": Thresholds.parse(row["thresholds"]),
                    "closed": bool(row["closed"]),
                }
            )
            for row in rows
        ]

    def thresholds(self) -> Thresholds:
        """Mức điểm trong Cài đặt, áp dụng cho đợt tạo từ lúc này."""
        text = self.db.get_setting("thresholds")
        return Thresholds.parse(text) if text else Thresholds()

    def set_thresholds(self, value: Thresholds) -> None:
        if value.errors():
            raise ValueError(value.errors()[0])
        self.db.set_setting("thresholds", value.text())

    def count(self) -> int:
        return self.db.query("SELECT COUNT(*) AS n FROM exams")[0]["n"]

    def create(
        self,
        item: ExamInput,
        questions: Sequence[Question],
        soldiers: Sequence[Soldier],
        rng: random.Random | None = None,
    ) -> int:
        """Rút câu, sinh mã đề và ghi cả đợt trong một giao dịch."""
        errors = item.errors()
        if not soldiers:
            errors.append("Chưa chọn người dự kiểm tra")
        if errors:
            raise ValueError(errors[0])
        rng = rng or random.SystemRandom()
        names = {q.topic_id: q.topic for q in questions}
        names |= {topic: "Chủ đề đã chọn" for topic in item.topic_shares if topic not in names}
        plan = make_plan(
            item.question_count,
            item.topic_shares,
            item.level_shares,
            count_stock(questions),
            names,
        )
        drawn = draw_questions(questions, plan, rng)
        with self.db.transaction() as db:
            exam_id = db.execute(
                "INSERT INTO exams(uid, name, unit, exam_date, minutes, question_count, "
                "thresholds) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    "".join(secrets.choice(_UID_LETTERS) for _ in range(6)),
                    normalize_text(item.name),
                    normalize_text(item.unit),
                    item.exam_date.isoformat(),
                    item.minutes,
                    item.question_count,
                    self.thresholds().text(),
                ),
            ).lastrowid
            copies = []
            for q in drawn:
                copy_id = db.execute(
                    "INSERT INTO exam_questions(exam_id, question_id, topic, level, content, "
                    "option_a, option_b, option_c, option_d, answer) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (exam_id, q.id, q.topic, q.level, q.content, *q.options, q.answer),
                ).lastrowid
                copies.append(ExamQuestion(copy_id, q.topic, q.level, q.content, q.options, ""))
            variants = {}
            codes = variant_codes(item.variant_count)
            for code in codes:
                variants[code] = db.execute(
                    "INSERT INTO exam_variants(exam_id, code) VALUES (?, ?)", (exam_id, code)
                ).lastrowid
                db.executemany(
                    "INSERT INTO exam_variant_items(variant_id, position, exam_question_id, "
                    "option_order) VALUES (?, ?, ?, ?)",
                    [
                        (variants[code], position, question.id, order)
                        for position, (question, order) in enumerate(
                            shuffle_variant(copies, rng), start=1
                        )
                    ],
                )
            db.executemany(
                "INSERT INTO exam_papers(exam_id, number, soldier_id, full_name, unit, "
                "variant_id) VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (exam_id, number, s.id, s.full_name, s.sub_unit_name, variants[code])
                    for number, (s, code) in enumerate(
                        zip(soldiers, assign_codes(len(soldiers), codes), strict=True), start=1
                    )
                ],
            )
        return exam_id

    def variants(self, exam_id: int) -> list[Variant]:
        rows = self.db.query(
            """
            SELECT v.code, i.option_order, q.*
            FROM exam_variants v
            JOIN exam_variant_items i ON i.variant_id = v.id
            JOIN exam_questions q ON q.id = i.exam_question_id
            WHERE v.exam_id = ? ORDER BY v.code, i.position
            """,
            (exam_id,),
        )
        items = defaultdict(list)
        for row in rows:
            options = tuple(row[name] for name in OPTION_FIELDS)
            question = ExamQuestion(
                row["id"], row["topic"], row["level"], row["content"], options, row["answer"]
            )
            items[row["code"]].append(VariantItem(question, row["option_order"]))
        return [Variant(code, tuple(group)) for code, group in items.items()]

    def papers(self, exam_id: int) -> list[Paper]:
        rows = self.db.query(
            """
            SELECT p.id, p.number, p.full_name, p.unit, p.soldier_id, v.code
            FROM exam_papers p JOIN exam_variants v ON v.id = p.variant_id
            WHERE p.exam_id = ? ORDER BY p.number
            """,
            (exam_id,),
        )
        return [Paper(**row) for row in rows]

    def rename(self, exam_id: int, name: str) -> None:
        name = normalize_text(name)
        if not name:
            raise ValueError("Chưa đặt tên đợt kiểm tra.")
        with self.db.transaction() as db:
            db.execute("UPDATE exams SET name = ? WHERE id = ?", (name, exam_id))

    def close(self, exam_id: int) -> None:
        """Kết thúc chấm: người chưa nộp phiếu tính là vắng."""
        with self.db.transaction() as db:
            db.execute("UPDATE exams SET closed = 1 WHERE id = ?", (exam_id,))

    def delete(self, exam_ids: Sequence[int]) -> None:
        papers = [paper.id for exam_id in exam_ids for paper in self.papers(exam_id)]
        with self.db.transaction() as db:
            db.executemany("DELETE FROM exams WHERE id = ?", [(i,) for i in exam_ids])
        for paper_id in papers:
            (self.db.path.parent / "scans" / f"{paper_id}.jpg").unlink(missing_ok=True)
