"""Chuẩn bị môi trường .venv rồi mở phần mềm từ mã nguồn.

Thư viện chỉ được tải lần đầu và khi requirements.txt thay đổi.
Thêm --chi-cai-dat để chuẩn bị mà không mở phần mềm, --cap-license để mở công cụ cấp key,
--dong-goi để tạo bộ cài gửi khách.
"""

import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
REQUIREMENTS = ROOT / "requirements.txt"
INSTALLED = VENV / "requirements-da-cai.txt"


def prepare() -> None:
    if not PYTHON.exists():
        print("Đang tạo môi trường .venv…", flush=True)
        venv.create(VENV, with_pip=True)
    wanted = REQUIREMENTS.read_bytes()
    if INSTALLED.exists() and INSTALLED.read_bytes() == wanted:
        return
    print("Đang tải thư viện, chỉ làm lần đầu hoặc khi có thay đổi…", flush=True)
    subprocess.run(
        [PYTHON, "-m", "pip", "install", "--disable-pip-version-check", "-r", REQUIREMENTS],
        check=True,
    )
    INSTALLED.write_bytes(wanted)


def main() -> int:
    try:
        prepare()
    except subprocess.CalledProcessError:
        print("Chưa cài được thư viện. Hãy kiểm tra mạng rồi chạy lại.")
        return 1
    if "--chi-cai-dat" in sys.argv:
        print("Đã sẵn sàng.")
        return 0
    script, arguments = ROOT / "main.py", sys.argv[1:]
    for option, name in (("--cap-license", "license_tool.py"), ("--dong-goi", "build.py")):
        if option in arguments:
            arguments.remove(option)
            script = ROOT / "tools" / name
    return subprocess.run([PYTHON, script, *arguments], cwd=ROOT).returncode


if __name__ == "__main__":
    sys.exit(main())
