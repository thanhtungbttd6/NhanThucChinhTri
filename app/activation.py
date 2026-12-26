"""Kiểm tra bản quyền khi mở phần mềm. Chỉ bản đóng gói mới đòi license key."""

import sys
from pathlib import Path

from app.core import license
from app.machine import machine_uuid

FILE = "license.key"
PREVIEW = "--thu-kich-hoat"  # mở màn hình kích hoạt khi chạy từ mã nguồn


def public_key() -> bytes:
    """Khóa công khai do `tools/license_tool.py` ghi vào trước khi đóng gói."""
    try:
        from app.license_public import PUBLIC_KEY
    except ImportError:
        return b""
    return bytes.fromhex(PUBLIC_KEY)


def ensure_activated(folder: Path) -> bool:
    """Trả về True nếu được phép chạy, hỏi key khi máy chưa kích hoạt."""
    if not getattr(sys, "frozen", False) and PREVIEW not in sys.argv:
        return True
    uuid, public, path = machine_uuid(), public_key(), folder / FILE

    def check(key: str) -> bool:
        return license.is_valid(key, uuid, public)

    try:
        if check(path.read_text(encoding="utf-8")):
            return True
    except (OSError, UnicodeDecodeError):
        pass
    from app.ui.activation import ActivationWindow

    return ActivationWindow(uuid, check, lambda key: path.write_text(key, encoding="utf-8")).run()
