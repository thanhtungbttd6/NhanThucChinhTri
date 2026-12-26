"""Tạo license key cho máy khách. Chỉ chạy trên máy của người cung cấp phần mềm.

Mở cửa sổ:      python tools/license_tool.py          (hoặc bấm đúp cap-license.bat)
Dòng lệnh:      python tools/license_tool.py --uuid <UUID> --ra license.key

Lần đầu chạy, công cụ sinh một cặp khóa. Khóa bí mật nằm ngoài thư mục mã nguồn, không bao giờ
đưa lên GitHub hay gửi cho khách. Mất khóa này thì không cấp thêm được key cho các bản đã gửi.
"""

import argparse
import csv
import hashlib
import secrets
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from platformdirs import user_data_path  # noqa: E402

from app.core import license  # noqa: E402

FOLDER_NAME = "NhanThucChinhTri-CapLicense"
SECRET_FILE = "khoa-bi-mat.txt"
LOG_FILE = "da-cap.csv"
PUBLIC_MODULE = ROOT / "app" / "license_public.py"


def secret_folder() -> Path:
    path = user_data_path(FOLDER_NAME, appauthor=False)
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_secret(folder: Path) -> bytes:
    """Đọc khóa bí mật, chưa có thì sinh mới. Không bao giờ ghi đè khóa đã có."""
    path = folder / SECRET_FILE
    if not path.exists():
        with path.open("x", encoding="ascii") as file:
            file.write(secrets.token_hex(32))
    secret = bytes.fromhex(path.read_text(encoding="ascii").strip())
    if len(secret) != 32:
        raise ValueError(f"Tệp khóa bí mật bị hỏng: {path}")
    return secret


def _expand(secret: bytes) -> tuple[int, bytes]:
    digest = hashlib.sha512(secret).digest()
    number = int.from_bytes(digest[:32], "little")
    return number & ((1 << 254) - 8) | (1 << 254), digest[32:]


def public_key(secret: bytes) -> bytes:
    return license.compress(license.multiply(_expand(secret)[0], license.BASE))


def sign(secret: bytes, message: bytes) -> bytes:
    """Ký Ed25519 theo RFC 8032."""
    number, prefix = _expand(secret)
    public = public_key(secret)
    nonce = license.hash_number(prefix + message)
    point = license.compress(license.multiply(nonce, license.BASE))
    challenge = license.hash_number(point + public + message)
    return point + ((nonce + challenge * number) % license.ORDER).to_bytes(32, "little")


def make_key(secret: bytes, uuid: str) -> str:
    if not license.clean_uuid(uuid):
        raise ValueError("UUID chưa đúng mẫu, ví dụ 4C4C4544-0051-3510-8052-B4C04F4A3732.")
    return license.format_key(sign(secret, license.message_for(uuid)))


def write_public_module(secret: bytes) -> None:
    """Ghi khóa công khai vào mã nguồn để đóng gói cùng phần mềm."""
    PUBLIC_MODULE.write_text(
        '"""Tệp tự sinh khi đóng gói, không sửa tay."""\n\n'
        f'PUBLIC_KEY = "{public_key(secret).hex()}"\n',
        encoding="utf-8",
    )


def record(folder: Path, customer: str, uuid: str, key: str) -> None:
    """Ghi sổ các key đã cấp, mở được bằng Excel."""
    path = folder / LOG_FILE
    new = not path.exists()
    with path.open("a", encoding="utf-8-sig" if new else "utf-8", newline="") as file:
        writer = csv.writer(file)
        if new:
            writer.writerow(("Thời gian", "Khách hàng", "UUID", "License key"))
        writer.writerow(
            (f"{datetime.now():%d/%m/%Y %H:%M}", customer, license.clean_uuid(uuid), key)
        )


def open_window(folder: Path, secret: bytes) -> int:
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices, QIcon
    from PySide6.QtWidgets import (
        QApplication,
        QFileDialog,
        QHBoxLayout,
        QLineEdit,
        QPlainTextEdit,
        QVBoxLayout,
        QWidget,
    )

    from app.paths import ASSETS
    from app.ui import theme
    from app.ui.widgets import Panel, button, label

    app = QApplication(sys.argv)
    theme.apply(app)
    window = QWidget()
    window.setObjectName("window")
    window.setWindowTitle("Cấp license key")
    window.setWindowIcon(QIcon(str(ASSETS / "app.ico")))
    window.resize(780, 620)
    outer = QVBoxLayout(window)
    panel = Panel(padding=28)
    outer.addWidget(panel)
    body = panel.body
    body.addWidget(label("Cấp license key", "title"))
    body.addWidget(
        label("Khách mở phần mềm lần đầu sẽ thấy UUID của máy. Dán UUID đó vào đây.", "muted", True)
    )
    body.addWidget(label("UUID của máy khách", "label"))
    uuid = QLineEdit()
    uuid.setPlaceholderText("4C4C4544-0051-3510-8052-B4C04F4A3732")
    body.addWidget(uuid)
    body.addWidget(label("Tên khách hàng, để bạn tự theo dõi", "label"))
    customer = QLineEdit()
    body.addWidget(customer)
    result = QPlainTextEdit()
    result.setReadOnly(True)
    result.setPlaceholderText("License key hiện ở đây")
    body.addWidget(result, 1)
    status = label("", "muted", wrap=True)
    body.addWidget(status)

    def create() -> None:
        try:
            key = make_key(secret, uuid.text())
        except ValueError as error:
            result.clear()
            status.setText(str(error))
            return
        result.setPlainText(key)
        try:
            record(folder, customer.text().strip(), uuid.text(), key)
            status.setText("Đã tạo key và ghi vào sổ. Gửi khách dòng key trên hoặc tệp key.")
        except OSError:
            status.setText("Đã tạo key nhưng chưa ghi được sổ, tệp da-cap.csv có thể đang mở.")
        copy.setEnabled(True)
        save.setEnabled(True)

    def copy_key() -> None:
        app.clipboard().setText(result.toPlainText())
        status.setText("Đã sao chép key.")

    def save_key() -> None:
        path, _ = QFileDialog.getSaveFileName(window, "Lưu tệp key", "license.key", "*.key")
        if path:
            Path(path).write_text(result.toPlainText(), encoding="utf-8")
            status.setText(f"Đã lưu {path}")

    foot = QHBoxLayout()
    open_folder = QUrl.fromLocalFile(str(folder))
    foot.addWidget(
        button(
            "Khóa bí mật và sổ cấp",
            "folder-open",
            on_click=lambda: QDesktopServices.openUrl(open_folder),
        )
    )
    foot.addStretch()
    copy = button("Sao chép", "copy", on_click=copy_key)
    save = button("Lưu tệp key", "save", on_click=save_key)
    for item in (copy, save):
        item.setEnabled(False)
        foot.addWidget(item)
    foot.addWidget(button("Tạo key", "key-round", "primary", create))
    uuid.textChanged.connect(lambda: (result.clear(), copy.setEnabled(False)))
    uuid.textChanged.connect(lambda: save.setEnabled(False))
    uuid.returnPressed.connect(create)
    body.addLayout(foot)
    window.show()
    return app.exec()


def main() -> int:
    parser = argparse.ArgumentParser(description="Tạo license key cho máy khách.")
    parser.add_argument("--uuid", help="UUID của máy khách")
    parser.add_argument("--khach", default="", help="tên khách hàng để ghi sổ")
    parser.add_argument("--ra", type=Path, help="tệp lưu key")
    options = parser.parse_args()
    folder = secret_folder()
    secret = load_secret(folder)
    if not options.uuid:
        return open_window(folder, secret)
    try:
        key = make_key(secret, options.uuid)
    except ValueError as error:
        print(error)
        return 1
    record(folder, options.khach, options.uuid, key)
    if options.ra:
        options.ra.write_text(key, encoding="utf-8")
    print(key)
    return 0


if __name__ == "__main__":
    sys.exit(main())
