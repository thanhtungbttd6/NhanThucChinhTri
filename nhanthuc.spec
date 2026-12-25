# Đóng gói: pyinstaller --noconfirm nhanthuc.spec
a = Analysis(
    ["main.py"],
    datas=[("assets", "assets")],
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
