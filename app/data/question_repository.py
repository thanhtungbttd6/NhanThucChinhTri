"""Truy vấn chủ đề và câu hỏi."""

import sqlite3
from collections.abc import Iterable
from dataclasses import asdict

from app.core.questions import DRAFT, Question, QuestionInput, Topic, content_key
from app.core.vietnamese import normalize_text
from app.data.database import Database

_FIELDS = (
    "topic_id, level, content, option_a, option_b, option_c, option_d, "
    "answer, explanation, source, source_url"
)


class QuestionRepository:
    def __init__(self, database: Database):
        self.db = database

    # --- Câu hỏi ---

    def questions(self) -> list[Question]:
        rows = self.db.query(
            """
            SELECT q.id, q.topic_id, t.name AS topic, q.level, q.content, q.option_a, q.option_b,
                   q.option_c, q.option_d, q.answer, q.explanation, q.source, q.source_url, q.status
            FROM questions q JOIN topics t ON t.id = q.topic_id ORDER BY q.id
            """
        )
        return [Question(**row) for row in rows]

    def count(self) -> int:
        return self.db.query("SELECT COUNT(*) AS n FROM questions")[0]["n"]

    def add(self, item: QuestionInput, status: str = DRAFT) -> int:
        self.add_many([item], status)
        return self.db.query("SELECT MAX(id) AS id FROM questions")[0]["id"]

    def add_many(self, items: Iterable[QuestionInput], status: str = DRAFT) -> int:
        """Ghi cả bộ câu hỏi trong một giao dịch, tự tạo chủ đề chưa có."""
        items = list(items)
        if any(item.errors() for item in items):
            raise ValueError("Câu hỏi chưa hợp lệ.")
        with self.db.transaction() as db:
            db.executemany(
                f"INSERT INTO questions({_FIELDS}, status) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(*self._values(db, item), status) for item in items],
            )
        return len(items)

    def add_missing(self, items: Iterable[QuestionInput]) -> int:
        """Thêm các câu chưa có trong ngân hàng, bỏ qua câu trùng nội dung."""
        known = {content_key(q.content) for q in self.questions()}
        return self.add_many(item for item in items if content_key(item.content) not in known)

    def update(self, question_id: int, item: QuestionInput, status: str) -> None:
        if item.errors():
            raise ValueError("Câu hỏi chưa hợp lệ.")
        with self.db.transaction() as db:
            db.execute(
                f"UPDATE questions SET ({_FIELDS}, status, updated_at) = "
                "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP) WHERE id = ?",
                (*self._values(db, item), status, question_id),
            )

    def set_status(self, question_ids: Iterable[int], status: str) -> None:
        with self.db.transaction() as db:
            db.executemany(
                "UPDATE questions SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                [(status, i) for i in question_ids],
            )

    def delete(self, question_ids: Iterable[int]) -> None:
        with self.db.transaction() as db:
            db.executemany("DELETE FROM questions WHERE id = ?", [(i,) for i in question_ids])

    @staticmethod
    def _values(db: sqlite3.Connection, item: QuestionInput) -> tuple:
        topics = {row["name"].casefold(): row["id"] for row in db.execute("SELECT * FROM topics")}
        topic_id = topics.get(item.topic.casefold())
        if topic_id is None:
            topic_id = db.execute("INSERT INTO topics(name) VALUES (?)", (item.topic,)).lastrowid
        values = {name: value for name, value in asdict(item).items() if name in _FIELDS}
        return tuple({**values, "topic_id": topic_id}[name] for name in _FIELDS.split(", "))

    # --- Chủ đề ---

    def topics(self) -> list[Topic]:
        rows = self.db.query(
            """
            SELECT t.id, t.name, t.icon, COUNT(q.id) AS question_count
            FROM topics t LEFT JOIN questions q ON q.topic_id = t.id
            GROUP BY t.id ORDER BY t.id
            """
        )
        return [Topic(**row) for row in rows]

    def save_topic(self, name: str, topic_id: int | None = None) -> None:
        name = normalize_text(name)
        if not name:
            raise ValueError("Chưa nhập tên chủ đề.")
        if any(t.name.casefold() == name.casefold() and t.id != topic_id for t in self.topics()):
            raise ValueError(f"Chủ đề “{name}” đã có.")
        with self.db.transaction() as db:
            if topic_id is None:
                db.execute("INSERT INTO topics(name) VALUES (?)", (name,))
            else:
                db.execute("UPDATE topics SET name = ? WHERE id = ?", (name, topic_id))

    def delete_topic(self, topic_id: int) -> None:
        try:
            with self.db.transaction() as db:
                db.execute("DELETE FROM topics WHERE id = ?", (topic_id,))
        except sqlite3.IntegrityError as error:
            raise ValueError(
                "Chủ đề vẫn còn câu hỏi. Hãy chuyển hoặc xóa câu hỏi trước."
            ) from error
