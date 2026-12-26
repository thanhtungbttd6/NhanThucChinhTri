"""Mở cửa sổ chính và chuyển qua lại giữa dữ liệu của đơn vị và dữ liệu mẫu."""

import logging
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import QProgressBar

from app.data.database import Database
from app.demo import FILES, FOLDER, create_demo, is_current
from app.ui import dialogs, forms, sound
from app.ui.window import MainWindow


class DemoJob(QThread):
    progress = Signal(int, int)

    def __init__(self, parent, folder: Path):
        super().__init__(parent)
        self._folder = folder
        self.failed = False

    def run(self) -> None:
        try:
            create_demo(self._folder, self.progress.emit)
        except Exception:
            logging.exception("Không tạo được dữ liệu mẫu")
            self.failed = True


class DemoDialog(dialogs.OverlayDialog):
    """Chờ tạo dữ liệu mẫu, tự đóng khi xong."""

    def __init__(self, parent, folder: Path):
        super().__init__(parent, 460)
        forms.dialog_title(
            self.body,
            "Đang chuẩn bị dữ liệu mẫu",
            "40 chiến sĩ, 300 câu hỏi và 5 đợt kiểm tra. Chỉ cần đợi ở lần đầu.",
        )
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 0)
        self.body.addWidget(self.bar)
        self.job = DemoJob(self, folder)
        self.job.progress.connect(self._advance)
        self.job.finished.connect(self.accept)

    def _advance(self, done: int, total: int) -> None:
        self.bar.setRange(0, total)
        self.bar.setValue(done)

    def run(self) -> bool:
        self.job.start()
        self.exec()
        self.job.wait()
        return not self.job.failed

    def reject(self) -> None:
        """Không cho đóng giữa chừng bằng phím Esc."""


class Session:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.demo_folder = self.folder / FOLDER
        self.window: MainWindow | None = None
        self._open(Database(self.folder / "data.db"), demo=False)

    def _open(self, database: Database, demo: bool) -> None:
        old = self.window
        forms.set_sample_files(self.demo_folder / FILES if demo else None)
        if old:
            database.set_setting("sound", "1" if sound.is_enabled() else "0")
        window = MainWindow(database, demo)
        window.switch_data.connect(self.switch, Qt.ConnectionType.QueuedConnection)
        self.window = window
        if old:
            window.show_page(window.home)
            window.setGeometry(old.geometry())
            window.setWindowState(old.windowState())
            window.show()
            old.force_close()
            old.db.close()
            old.deleteLater()

    def switch(self, demo: bool, fresh: bool = False) -> None:
        current = self.window
        path = self.demo_folder / "data.db"
        if demo and (fresh or not is_current(self.demo_folder)):
            if current.db.path == path:
                current.db.close()  # Windows không cho thay tệp đang mở
            if not DemoDialog(current, self.demo_folder).run():
                text = "Kiểm tra ổ đĩa còn chỗ trống rồi thử lại. Dữ liệu của bạn vẫn còn nguyên."
                dialogs.inform(current, "error", "Chưa tạo được dữ liệu mẫu", text)
                demo = False
                if current.db.path != path:
                    return
        self._open(Database(path if demo else self.folder / "data.db"), demo)

    def close(self) -> None:
        self.window.db.close()
