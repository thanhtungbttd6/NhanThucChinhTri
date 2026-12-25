"""Sao lưu và phục hồi toàn bộ dữ liệu: tệp SQLite kèm ảnh phiếu, gói trong một tệp zip."""

import re
import shutil
import sqlite3
import tempfile
import zipfile
import zlib
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from app.data.database import Database

_DATABASE = "data.db"
_SCAN = re.compile(r"scans/\d+\.jpg")  # chỉ giải nén đúng ảnh phiếu, bỏ mọi tên khác
_TABLES = {"settings", "sub_units", "soldiers"}


def save_backup(database: Database, target: Path) -> int:
    """Ghi bản sao lưu và trả về số ảnh phiếu kèm theo. Lỗi giữa chừng thì tệp cũ còn nguyên."""
    target = Path(target)
    images = sorted((database.path.parent / "scans").glob("*.jpg"))
    partial = target.with_name(target.name + ".tam")
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            copy = Path(folder) / _DATABASE
            _copy_database(database.connection, copy)
            with zipfile.ZipFile(partial, "w", zipfile.ZIP_STORED) as archive:
                archive.write(copy, _DATABASE, zipfile.ZIP_DEFLATED)
                for image in images:
                    archive.write(image, f"scans/{image.name}")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return len(images)


def _copy_database(source: sqlite3.Connection, target: Path) -> None:
    copy = sqlite3.connect(target)
    try:
        source.backup(copy)
    finally:
        copy.close()


def _paper_codes(database: Database) -> dict[int, tuple[str, int]]:
    rows = database.query(
        "SELECT p.id, e.uid, p.number FROM exam_papers p JOIN exams e ON e.id = p.exam_id"
    )
    return {row["id"]: (row["uid"], row["number"]) for row in rows}


def restore_backup(
    database: Database, source: Path, confirm: Callable[[int, int], bool] = lambda *_: True
) -> bool:
    """Thay dữ liệu đang dùng bằng bản sao lưu (.zip hoặc .db).

    Bản sao lưu được kiểm tra và nâng cấp ở thư mục tạm trước, sau đó dữ liệu hiện tại được
    sao lưu vào thư mục `backups`. `confirm` nhận số chiến sĩ và số đợt trong bản sao lưu.
    """
    source = Path(source)
    root = database.path.parent
    with tempfile.TemporaryDirectory(dir=root, ignore_cleanup_errors=True) as name:
        folder = Path(name)
        with_images = source.suffix.lower() == ".zip"
        try:
            if with_images:
                _extract(source, folder)
            else:
                shutil.copyfile(source, folder / _DATABASE)
            incoming = _open_checked(folder / _DATABASE)
        except (sqlite3.DatabaseError, zipfile.BadZipFile, zlib.error, KeyError, EOFError) as error:
            raise ValueError("Tệp này không phải bản sao lưu của phần mềm hoặc đã hỏng.") from error
        except RuntimeError as error:
            raise ValueError(str(error)) from error
        try:
            counts = [
                incoming.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]
                for table in ("soldiers WHERE hidden = 0", "exams")
            ]
            if not confirm(*counts):
                return False
            stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
            save_backup(database, _backup_folder(root) / f"data-truoc-phuc-hoi-{stamp}.zip")
            before, after = _paper_codes(database), _paper_codes(incoming)
            scans, old_scans = root / "scans", folder / "anh-cu"
            if with_images:
                # Đổi thư mục ảnh trước: nếu ảnh đang bị chương trình khác giữ thì dừng ở đây.
                scans.mkdir(exist_ok=True)
                (folder / "scans").mkdir(exist_ok=True)
                scans.rename(old_scans)
                (folder / "scans").rename(scans)
            try:
                incoming.connection.backup(database.connection)
            except sqlite3.Error as error:
                if with_images:
                    scans.rename(folder / "anh-moi")
                    old_scans.rename(scans)
                raise OSError("Không ghi được dữ liệu") from error
        finally:
            incoming.close()
        if not with_images:
            # Bản .db không kèm ảnh: chỉ giữ ảnh đang có của đúng bài đó.
            for image in scans.glob("*.jpg"):
                paper = int(image.stem) if image.stem.isdecimal() else -1
                if paper not in after or before.get(paper) != after[paper]:
                    image.unlink(missing_ok=True)
    return True


def _backup_folder(root: Path) -> Path:
    folder = root / "backups"
    folder.mkdir(exist_ok=True)
    return folder


def _extract(source: Path, folder: Path) -> None:
    with zipfile.ZipFile(source) as archive:
        archive.extract(_DATABASE, folder)
        for name in archive.namelist():
            if _SCAN.fullmatch(name):
                archive.extract(name, folder)


def _open_checked(path: Path) -> Database:
    """Mở bản sao ở thư mục tạm: đúng dữ liệu của phần mềm, không hỏng, đã nâng cấu trúc."""
    probe = sqlite3.connect(path)
    try:
        tables = {row[0] for row in probe.execute("SELECT name FROM sqlite_master")}
        if not tables >= _TABLES or probe.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError
    finally:
        probe.close()
    return Database(path)
