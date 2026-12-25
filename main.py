"""Điểm khởi chạy ứng dụng."""

import logging
import sqlite3
import sys
from logging.handlers import RotatingFileHandler

from PySide6.QtWidgets import QApplication, QMessageBox

from app import APP_ID, APP_NAME, __version__
from app.data.database import Database
from app.paths import data_dir
from app.ui import dialogs, sound, theme
from app.ui.window import MainWindow


def set_windows_app_id() -> None:
    """Để thanh tác vụ Windows hiện đúng icon của phần mềm."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)


def main() -> int:
    folder = data_dir()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            RotatingFileHandler(
                folder / "app.log", maxBytes=500_000, backupCount=2, encoding="utf-8"
            )
        ],
    )
    set_windows_app_id()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    theme.apply(app)

    try:
        database = Database(folder / "data.db")
    except (sqlite3.Error, RuntimeError, OSError) as error:
        logging.exception("Không mở được dữ liệu")
        QMessageBox.critical(None, APP_NAME, f"Không mở được dữ liệu.\n{error}")
        return 1

    window = MainWindow(database)

    reporting = False

    def report(kind, value, trace) -> None:
        """Ghi nhật ký và báo một lần, kể cả khi lỗi lặp lại lúc hộp thoại đang mở."""
        nonlocal reporting
        logging.error("Lỗi chưa xử lý", exc_info=(kind, value, trace))
        if reporting:
            return
        reporting = True
        text = "Dữ liệu đã lưu vẫn còn nguyên. Chi tiết lỗi được ghi trong:"
        try:
            dialogs.inform(window, "error", "Có lỗi xảy ra", f"{text}\n{folder / 'app.log'}")
        finally:
            reporting = False

    sys.excepthook = report
    window.showMaximized()
    sound.play("welcome")
    code = app.exec()
    database.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
