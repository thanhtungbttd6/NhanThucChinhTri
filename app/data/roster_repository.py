"""Truy vấn chiến sĩ và đơn vị trực thuộc."""

import sqlite3
from collections.abc import Iterable
from dataclasses import astuple

from app.core.roster import Soldier, SoldierInput, SubUnit
from app.core.vietnamese import normalize_text, text_key
from app.data.database import Database


class RosterRepository:
    def __init__(self, database: Database):
        self.db = database

    # --- Chiến sĩ ---

    def soldiers(self) -> list[Soldier]:
        rows = self.db.query(
            """
            SELECT s.id, s.full_name, s.rank, s.position, s.hometown, s.squad,
                   s.sub_unit_id, u.name AS sub_unit_name
            FROM soldiers s JOIN sub_units u ON u.id = s.sub_unit_id
            WHERE s.hidden = 0
            """
        )
        return [Soldier(**row) for row in rows]

    def count(self) -> int:
        return self.db.query("SELECT COUNT(*) AS n FROM soldiers WHERE hidden = 0")[0]["n"]

    def add(self, sub_unit_id: int, item: SoldierInput) -> int:
        self.add_many(sub_unit_id, [item])
        return self.db.query("SELECT MAX(id) AS id FROM soldiers")[0]["id"]

    def add_many(self, sub_unit_id: int, items: Iterable[SoldierInput]) -> int:
        """Ghi cả danh sách trong một giao dịch: lỗi một dòng thì không ghi dòng nào."""
        rows = []
        for item in items:
            if item.errors():
                raise ValueError("Hồ sơ chưa hợp lệ.")
            rows.append((sub_unit_id, *astuple(item)))
        with self.db.transaction() as db:
            db.executemany(
                "INSERT INTO soldiers(sub_unit_id, full_name, rank, position, hometown, squad) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                rows,
            )
        return len(rows)

    def update(self, soldier_id: int, sub_unit_id: int, item: SoldierInput) -> None:
        if item.errors():
            raise ValueError("Hồ sơ chưa hợp lệ.")
        with self.db.transaction() as db:
            db.execute(
                """
                UPDATE soldiers SET sub_unit_id = ?, full_name = ?, rank = ?, position = ?,
                    hometown = ?, squad = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (
                    sub_unit_id,
                    item.full_name,
                    item.rank,
                    item.position,
                    item.hometown,
                    item.squad,
                    soldier_id,
                ),
            )

    def delete(self, soldier_ids: Iterable[int]) -> None:
        """Xóa hồ sơ. Người đã có kết quả kiểm tra chỉ bị ẩn để giữ lịch sử."""
        graded = """SELECT 1 FROM exam_papers p JOIN results r ON r.paper_id = p.id
                    WHERE p.soldier_id = soldiers.id"""
        ids = [(i,) for i in soldier_ids]
        with self.db.transaction() as db:
            db.executemany(
                f"UPDATE soldiers SET hidden = 1 WHERE id = ? AND EXISTS ({graded})", ids
            )
            db.executemany("DELETE FROM soldiers WHERE id = ? AND hidden = 0", ids)

    # --- Đơn vị trực thuộc ---

    def sub_units(self) -> list[SubUnit]:
        rows = self.db.query(
            """
            SELECT u.id, u.name, COUNT(s.id) AS soldier_count
            FROM sub_units u LEFT JOIN soldiers s ON s.sub_unit_id = u.id AND s.hidden = 0
            GROUP BY u.id
            """
        )
        return sorted((SubUnit(**row) for row in rows), key=lambda u: text_key(u.name))

    def save_sub_unit(self, name: str, sub_unit_id: int | None = None) -> None:
        name = normalize_text(name)
        if not name:
            raise ValueError("Chưa nhập tên đơn vị.")
        if any(
            u.name.casefold() == name.casefold() and u.id != sub_unit_id for u in self.sub_units()
        ):
            raise ValueError(f"Đơn vị “{name}” đã có.")
        with self.db.transaction() as db:
            if sub_unit_id is None:
                db.execute("INSERT INTO sub_units(name) VALUES (?)", (name,))
            else:
                db.execute("UPDATE sub_units SET name = ? WHERE id = ?", (name, sub_unit_id))

    def delete_sub_unit(self, sub_unit_id: int) -> None:
        try:
            with self.db.transaction() as db:
                db.execute("DELETE FROM sub_units WHERE id = ?", (sub_unit_id,))
        except sqlite3.IntegrityError as error:
            raise ValueError(
                "Đơn vị vẫn còn chiến sĩ, hoặc còn người đã xóa "
                "nhưng được giữ lại kết quả kiểm tra."
            ) from error
