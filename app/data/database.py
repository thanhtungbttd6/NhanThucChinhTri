"""Kết nối SQLite, nâng cấp cấu trúc bảng và sao lưu."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

# Mỗi phần tử nâng cấu trúc lên một phiên bản. Chỉ thêm vào cuối, không sửa mục cũ.
MIGRATIONS = (
    """
    CREATE TABLE settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    CREATE TABLE sub_units (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE
    );
    CREATE TABLE soldiers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sub_unit_id INTEGER NOT NULL REFERENCES sub_units(id) ON DELETE RESTRICT,
        full_name TEXT NOT NULL,
        rank TEXT NOT NULL,
        position TEXT NOT NULL,
        hometown TEXT NOT NULL,
        squad TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE INDEX soldiers_sub_unit ON soldiers(sub_unit_id);
    INSERT INTO sub_units(name) VALUES ('Trung đội 1'), ('Trung đội 2'), ('Trung đội 3');
    """,
    """
    CREATE TABLE topics (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        icon TEXT NOT NULL DEFAULT 'folder'
    );
    CREATE TABLE questions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        topic_id INTEGER NOT NULL REFERENCES topics(id) ON DELETE RESTRICT,
        level INTEGER NOT NULL CHECK (level IN (1, 2, 3)),
        content TEXT NOT NULL,
        option_a TEXT NOT NULL,
        option_b TEXT NOT NULL,
        option_c TEXT NOT NULL,
        option_d TEXT NOT NULL,
        answer TEXT NOT NULL CHECK (answer IN ('A', 'B', 'C', 'D')),
        explanation TEXT NOT NULL,
        source TEXT NOT NULL,
        source_url TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('draft', 'approved')),
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE INDEX questions_topic ON questions(topic_id);
    INSERT INTO topics(name, icon) VALUES
        ('Đảng Cộng sản Việt Nam', 'flag'),
        ('Tư tưởng Hồ Chí Minh', 'star'),
        ('Lịch sử, truyền thống Quân đội', 'shield'),
        ('Công tác đảng, công tác chính trị', 'messages-square'),
        ('Pháp luật, kỷ luật Quân đội', 'scale'),
        ('Nghị quyết, nhiệm vụ mới', 'scroll-text'),
        ('Quân khu 3', 'map'),
        ('Sư đoàn 395', 'award');
    """,
)
BACKUPS_KEPT = 10


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        existed = self.path.exists()
        self.connection = sqlite3.connect(self.path, isolation_level=None)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute("PRAGMA journal_mode = WAL")
        self.connection.execute("PRAGMA synchronous = FULL")
        self._migrate(existed)
        if existed:
            self._daily_backup()

    def close(self) -> None:
        self.connection.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Ghi trọn vẹn tất cả hoặc không ghi gì."""
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            yield self.connection
        except BaseException:
            self.connection.execute("ROLLBACK")
            raise
        self.connection.execute("COMMIT")

    def query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        return self.connection.execute(sql, params).fetchall()

    def backup(self, label: str) -> Path:
        folder = self.path.parent / "backups"
        folder.mkdir(exist_ok=True)
        target = folder / f"{self.path.stem}-{label}.db"
        copy = sqlite3.connect(target)
        try:
            self.connection.backup(copy)
        finally:
            copy.close()
        return target

    def _daily_backup(self) -> None:
        folder = self.path.parent / "backups"
        label = f"ngay-{date.today():%Y%m%d}"
        if not (folder / f"{self.path.stem}-{label}.db").exists():
            self.backup(label)
        for old in sorted(folder.glob(f"{self.path.stem}-ngay-*.db"))[:-BACKUPS_KEPT]:
            old.unlink(missing_ok=True)

    def _migrate(self, existed: bool) -> None:
        version = self.connection.execute("PRAGMA user_version").fetchone()[0]
        if version > len(MIGRATIONS):
            raise RuntimeError(
                "Tệp dữ liệu được tạo bởi phiên bản phần mềm mới hơn. "
                "Hãy cài phiên bản mới nhất để mở."
            )
        if version == len(MIGRATIONS):
            return
        if existed and version:
            self.backup(f"truoc-nang-cap-v{version}-{datetime.now():%Y%m%d%H%M%S}")
        with self.transaction() as db:
            for script in MIGRATIONS[version:]:
                for statement in script.split(";"):
                    if statement.strip():
                        db.execute(statement)
            db.execute(f"PRAGMA user_version = {len(MIGRATIONS)}")

    def get_setting(self, key: str, default: str = "") -> str:
        rows = self.query("SELECT value FROM settings WHERE key = ?", (key,))
        return rows[0]["value"] if rows else default

    def set_setting(self, key: str, value: str) -> None:
        with self.transaction() as db:
            db.execute(
                "INSERT INTO settings(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
