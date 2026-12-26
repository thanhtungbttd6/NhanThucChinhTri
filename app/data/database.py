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
    # Câu hỏi, tên và đơn vị được chép lại, nên sửa ngân hàng hay danh sách không đổi đề đã tạo.
    """
    CREATE TABLE exams (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        uid TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        unit TEXT NOT NULL,
        exam_date TEXT NOT NULL,
        minutes INTEGER NOT NULL,
        question_count INTEGER NOT NULL,
        thresholds TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE exam_questions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        exam_id INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
        question_id INTEGER REFERENCES questions(id) ON DELETE SET NULL,
        topic TEXT NOT NULL,
        level INTEGER NOT NULL,
        content TEXT NOT NULL,
        option_a TEXT NOT NULL,
        option_b TEXT NOT NULL,
        option_c TEXT NOT NULL,
        option_d TEXT NOT NULL,
        answer TEXT NOT NULL CHECK (answer IN ('A', 'B', 'C', 'D'))
    );
    CREATE TABLE exam_variants (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        exam_id INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
        code TEXT NOT NULL,
        UNIQUE (exam_id, code)
    );
    CREATE TABLE exam_variant_items (
        variant_id INTEGER NOT NULL REFERENCES exam_variants(id) ON DELETE CASCADE,
        position INTEGER NOT NULL,
        exam_question_id INTEGER NOT NULL REFERENCES exam_questions(id) ON DELETE CASCADE,
        option_order TEXT NOT NULL,
        PRIMARY KEY (variant_id, position)
    );
    CREATE TABLE exam_papers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        exam_id INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
        number INTEGER NOT NULL,
        soldier_id INTEGER REFERENCES soldiers(id) ON DELETE SET NULL,
        full_name TEXT NOT NULL,
        unit TEXT NOT NULL,
        variant_id INTEGER NOT NULL REFERENCES exam_variants(id) ON DELETE CASCADE,
        UNIQUE (exam_id, number)
    );
    CREATE INDEX exam_questions_exam ON exam_questions(exam_id);
    CREATE INDEX exam_questions_source ON exam_questions(question_id);
    CREATE INDEX exam_variant_items_question ON exam_variant_items(exam_question_id);
    CREATE INDEX exam_papers_soldier ON exam_papers(soldier_id);
    CREATE INDEX exam_papers_variant ON exam_papers(variant_id);
    """,
    # Mỗi bài một kết quả. `doubts` là số thứ tự các câu cần nhìn lại, cách nhau dấu phẩy.
    """
    CREATE TABLE results (
        paper_id INTEGER PRIMARY KEY REFERENCES exam_papers(id) ON DELETE CASCADE,
        answers TEXT NOT NULL,
        correct INTEGER NOT NULL,
        doubts TEXT NOT NULL,
        confirmed INTEGER NOT NULL CHECK (confirmed IN (0, 1)),
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    ALTER TABLE soldiers ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0;
    """,
    "ALTER TABLE exams ADD COLUMN closed INTEGER NOT NULL DEFAULT 0 CHECK (closed IN (0, 1))",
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
