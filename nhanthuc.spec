# Đóng gói bằng dong-goi.bat (tools/build.py), tệp này không chạy riêng.
from pathlib import Path

if not Path("app/license_public.py").exists():
    raise SystemExit("Chưa có khóa công khai của license. Hãy chạy dong-goi.bat.")
a = Analysis(
    ["main.py"],
    datas=[("assets", "assets"), ("build/du-lieu-mau", "du-lieu-mau")],
    hiddenimports=["app.license_public"],
    excludes=["tkinter", "pytest", "PIL"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name="KiemTraNhanThuc",
    icon="assets/app.ico",
    console=False,
)
COLLECT(exe, a.binaries, a.datas, name="KiemTraNhanThuc")
