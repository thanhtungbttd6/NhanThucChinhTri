"""Đóng gói bản gửi khách: khóa công khai, dữ liệu mẫu, tệp .exe và bộ cài. Chạy trên Windows.

Bấm đúp dong-goi.bat, hoặc: python tools/build.py
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from license_tool import load_secret, secret_folder, write_public_module  # noqa: E402

from app import __version__  # noqa: E402
from app.demo import FOLDER, create_demo  # noqa: E402

NAME = "KiemTraNhanThuc"
PROGRAM = ROOT / "dist" / NAME


def find_inno() -> Path | None:
    """Trình tạo bộ cài Inno Setup, cài cho mọi người dùng hoặc riêng người dùng này."""
    places = [os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")]
    if local := os.environ.get("LOCALAPPDATA"):
        places.append(str(Path(local) / "Programs"))
    found = [
        path for place in places if place for path in Path(place).glob("Inno Setup */ISCC.exe")
    ]
    return max(found, default=None)


def make_demo() -> None:
    from PySide6.QtWidgets import QApplication

    from app.ui import theme

    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    create_demo(ROOT / "build" / FOLDER)


def main() -> int:
    folder = secret_folder()
    print(f"1/4 Khóa license. Khóa bí mật nằm ở: {folder}", flush=True)
    write_public_module(load_secret(folder))
    print("2/4 Tạo dữ liệu mẫu…", flush=True)
    (ROOT / "build").mkdir(exist_ok=True)
    make_demo()
    print("3/4 Đóng gói phần mềm, mất vài phút…", flush=True)
    command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN"]
    subprocess.run([*command, ROOT / "nhanthuc.spec"], cwd=ROOT, check=True)
    print("4/4 Tạo bộ cài…", flush=True)
    inno = find_inno()
    if inno:
        subprocess.run(
            [inno, "/Q", f"/DAppVersion={__version__}", ROOT / "installer.iss"], check=True
        )
        result = ROOT / "dist" / f"CaiDat-{NAME}-{__version__}.exe"
    else:
        print("Máy chưa có Inno Setup nên chỉ tạo tệp .zip.")
        print("Muốn có bộ cài .exe: cài https://jrsoftware.org/isdl.php rồi chạy lại.")
        base = ROOT / "dist" / f"{NAME}-{__version__}"
        result = Path(shutil.make_archive(str(base), "zip", PROGRAM.parent, PROGRAM.name))
    print(f"\nXong. Gửi khách tệp này:\n{result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
