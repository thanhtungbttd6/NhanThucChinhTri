"""Truy vấn bài làm và kết quả. Ảnh phiếu đã nắn phẳng nằm trong thư mục scans cạnh tệp dữ liệu."""

from collections.abc import Iterable, Sequence
from pathlib import Path

from app.core.exams import Exam, sheet_code
from app.core.grading import Result, count_correct
from app.core.questions import LETTERS
from app.core.statistics import Attempt
from app.data.database import Database

_SELECT = """
    SELECT p.id, p.number, p.full_name, p.unit, v.code, e.question_count, e.id AS exam_id,
           p.soldier_id,
           r.answers, r.correct, r.doubts, r.confirmed
    FROM exam_papers p
    JOIN exams e ON e.id = p.exam_id
    JOIN exam_variants v ON v.id = p.variant_id
    LEFT JOIN results r ON r.paper_id = p.id
"""


class ResultRepository:
    def __init__(self, database: Database):
        self.db = database
        self.folder = database.path.parent / "scans"

    @staticmethod
    def _result(row) -> Result:
        values = {name: row[name] for name in ("id", "number", "full_name", "unit", "code")}
        if row["answers"] is not None:
            values |= {
                "answers": row["answers"],
                "correct": row["correct"],
                "doubts": tuple(int(n) for n in row["doubts"].split(",") if n),
                "confirmed": bool(row["confirmed"]),
            }
        return Result(question_count=row["question_count"], **values)

    def results(self, exam_id: int) -> list[Result]:
        rows = self.db.query(_SELECT + "WHERE e.id = ? ORDER BY p.number", (exam_id,))
        return [self._result(row) for row in rows]

    def attempts(self, exams: Sequence[Exam]) -> list[Attempt]:
        """Mọi người dự của các đợt, kể cả người chưa nộp phiếu."""
        by_id = {exam.id: exam for exam in exams}
        rows = self.db.query(_SELECT + "ORDER BY e.exam_date, e.id, p.number")
        return [
            Attempt(row["soldier_id"], by_id[row["exam_id"]], self._result(row))
            for row in rows
            if row["exam_id"] in by_id
        ]

    def result(self, paper_id: int) -> Result:
        return self._result(self.db.query(_SELECT + "WHERE p.id = ?", (paper_id,))[0])

    def find(self, code: str) -> tuple[int, Result] | None:
        """Tìm bài theo số phiếu in trong QR, ví dụ "ABC234-007". Trả về (id đợt, bài)."""
        uid, _, number = code.rpartition("-")
        if not number.isdecimal():
            return None
        rows = self.db.query(_SELECT + "WHERE e.uid = ? AND p.number = ?", (uid, int(number)))
        if not rows or sheet_code(uid, int(number)) != code:
            return None
        return rows[0]["exam_id"], self._result(rows[0])

    def key(self, paper_id: int) -> str:
        """Đáp án đúng của mã đề người đó làm, theo thứ tự câu trên phiếu."""
        rows = self.db.query(
            """
            SELECT q.answer, i.option_order
            FROM exam_papers p
            JOIN exam_variant_items i ON i.variant_id = p.variant_id
            JOIN exam_questions q ON q.id = i.exam_question_id
            WHERE p.id = ? ORDER BY i.position
            """,
            (paper_id,),
        )
        return "".join(LETTERS[row["option_order"].index(row["answer"])] for row in rows)

    def save(
        self,
        paper_id: int,
        answers: str,
        doubts: Iterable[int] = (),
        confirmed: bool = True,
        image: bytes | None = None,
    ) -> None:
        """Ghi bài làm và tính lại số câu đúng. `image` là ảnh JPEG mới, None thì giữ ảnh cũ."""
        correct = count_correct(answers, self.key(paper_id))
        temporary = None
        if image is not None:
            self.folder.mkdir(exist_ok=True)
            temporary = self.image_path(paper_id).with_suffix(".tmp")
            temporary.write_bytes(image)
        with self.db.transaction() as db:
            db.execute(
                """
                INSERT INTO results(paper_id, answers, correct, doubts, confirmed)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(paper_id) DO UPDATE SET answers = excluded.answers,
                    correct = excluded.correct, doubts = excluded.doubts,
                    confirmed = excluded.confirmed, updated_at = CURRENT_TIMESTAMP
                """,
                (paper_id, answers, correct, ",".join(map(str, doubts)), int(confirmed)),
            )
            if temporary:
                temporary.replace(self.image_path(paper_id))

    def delete(self, paper_ids: Iterable[int]) -> None:
        paper_ids = list(paper_ids)
        with self.db.transaction() as db:
            db.executemany("DELETE FROM results WHERE paper_id = ?", [(i,) for i in paper_ids])
        for paper_id in paper_ids:
            self.image_path(paper_id).unlink(missing_ok=True)

    def image_path(self, paper_id: int) -> Path:
        return self.folder / f"{paper_id}.jpg"
