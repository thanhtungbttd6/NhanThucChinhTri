"""Màn hình nhập license key ở lần mở đầu tiên của bản cài trên máy khách."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEventLoop, QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from app import APP_NAME
from app.paths import ASSETS
from app.ui import icons, theme
from app.ui.widgets import Panel, button, label


class ActivationWindow(QWidget):
    """`check` nhận key và trả về đúng hay sai, `save` lưu key đã đúng."""

    def __init__(self, uuid: str, check: Callable[[str], bool], save: Callable[[str], None]):
        super().__init__()
        self._check, self._save = check, save
        self.activated = False
        self._loop = QEventLoop(self)
        self.setObjectName("window")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setWindowTitle(f"Kích hoạt - {APP_NAME}")
        self.setWindowIcon(QIcon(str(ASSETS / "app.ico")))
        self.setMinimumSize(760, 600)
        self.resize(900, 640)
        outer = QVBoxLayout(self)
        outer.addStretch()
        panel = Panel(padding=30, radius=22)
        panel.setFixedWidth(700)
        outer.addWidget(panel, alignment=Qt.AlignmentFlag.AlignHCenter)
        outer.addStretch()
        body = panel.body

        head = QHBoxLayout()
        head.setSpacing(16)
        head.addWidget(icons.Illustration("logo", QSize(56, 56)))
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label("Kích hoạt phần mềm", "title"))
        texts.addWidget(label("Mỗi license key chỉ dùng cho một máy, không cần mạng.", "muted"))
        head.addLayout(texts, 1)
        body.addLayout(head)
        body.addSpacing(6)

        body.addWidget(label("1. Gửi UUID của máy này cho người cung cấp phần mềm", "label"))
        row = QHBoxLayout()
        self.uuid = QLineEdit(uuid or "Không đọc được UUID của máy")
        self.uuid.setReadOnly(True)
        self.uuid.setAccessibleName("UUID của máy")
        row.addWidget(self.uuid, 1)
        self.copy_button = button("Sao chép", "copy", on_click=self._copy)
        self.copy_button.setEnabled(bool(uuid))
        row.addWidget(self.copy_button)
        body.addLayout(row)
        body.addSpacing(6)

        body.addWidget(label("2. Dán license key nhận được, hoặc chọn tệp license.key", "label"))
        self.key = QPlainTextEdit()
        self.key.setAccessibleName("License key")
        self.key.setPlaceholderText("XXXXXX-XXXXXX-XXXXXX-…")
        self.key.setFixedHeight(104)
        self.key.setTabChangesFocus(True)
        self.key.textChanged.connect(self._typed)
        body.addWidget(self.key)
        self.error = label("", "error", wrap=True)
        self.error.setFixedHeight(48)
        self.error.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        body.addWidget(self.error)
        foot = QHBoxLayout()
        foot.addWidget(button("Chọn tệp key", "folder-open", on_click=self._pick))
        foot.addStretch()
        foot.addWidget(button("Thoát", on_click=self.close))
        self.activate_button = button("Kích hoạt", "key-round", "primary", self.activate)
        self.activate_button.setEnabled(False)
        self.activate_button.setDefault(True)
        foot.addWidget(self.activate_button)
        body.addLayout(foot)
        note = QHBoxLayout()
        mark = QLabel()
        mark.setPixmap(icons.pixmap("wifi-off", theme.MOSS, 18))
        note.addStretch()
        note.addWidget(mark)
        note.addWidget(label("Chạy hoàn toàn ngoại tuyến", "muted"))
        note.addStretch()
        outer.addLayout(note)

    def run(self) -> bool:
        """Chờ tới khi kích hoạt xong hoặc người dùng đóng cửa sổ."""
        app = QApplication.instance()
        app.setQuitOnLastWindowClosed(False)
        self.show()
        self._loop.exec()
        app.setQuitOnLastWindowClosed(True)
        return self.activated

    def closeEvent(self, event) -> None:
        self._loop.quit()
        super().closeEvent(event)

    def _typed(self) -> None:
        self.error.setText("")
        self.activate_button.setEnabled(bool(self.key.toPlainText().strip()))

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.uuid.text())
        self.copy_button.setText("Đã sao chép")

    def _pick(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn tệp license", "", "License key (*.key *.txt)"
        )
        if path:
            self.load_file(Path(path))

    def load_file(self, path: Path) -> None:
        try:
            self.key.setPlainText(path.read_text(encoding="utf-8-sig").strip())
        except (OSError, UnicodeDecodeError):
            self.error.setText("Không đọc được tệp này.")
            return
        self.activate()

    def activate(self) -> None:
        key = self.key.toPlainText().strip()
        if not self._check(key):
            self.error.setText(
                "Key không đúng với máy này. Hãy kiểm tra đã dán đủ key, và key được tạo từ "
                "đúng UUID ở trên."
            )
            return
        try:
            self._save(key)
        except OSError as error:
            self.error.setText(f"Không lưu được key: {error.strerror or error}")
            return
        self.activated = True
        self.close()
