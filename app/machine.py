"""UUID của máy, dùng để gắn license key."""

import logging
import sys
import uuid

from app.core.license import clean_uuid

_RSMB = 0x52534D42
# Vài bo mạch chủ để UUID mặc định giống nhau trên mọi máy, không dùng được để phân biệt.
_SHARED = {"03000200-0400-0500-0006-000700080009", "12345678-1234-5678-90AB-CDDEEFAABBCC"}


def machine_uuid() -> str:
    """UUID của bo mạch chủ, cùng giá trị với Win32_ComputerSystemProduct trong PowerShell.

    Bo mạch không ghi UUID riêng thì dùng mã cài đặt Windows. Chuỗi rỗng nếu không đọc được.
    """
    if sys.platform != "win32":
        return ""
    try:
        return _smbios_uuid(_read_smbios()) or _windows_guid()
    except OSError:
        logging.exception("Không đọc được UUID của máy")
        return ""


def _read_smbios() -> bytes:
    import ctypes

    kernel = ctypes.windll.kernel32
    size = kernel.GetSystemFirmwareTable(_RSMB, 0, None, 0)
    buffer = ctypes.create_string_buffer(size)
    kernel.GetSystemFirmwareTable(_RSMB, 0, buffer, size)
    return buffer.raw


def _smbios_uuid(raw: bytes) -> str:
    """Tìm khối "System Information" (loại 1) trong bảng SMBIOS."""
    table = raw[8:]  # 8 byte đầu là phần mô tả của Windows
    start = 0
    while start + 4 <= len(table):
        kind, length = table[start], table[start + 1]
        if length < 4 or kind == 127:
            break
        if kind == 1 and length >= 24:
            data = table[start + 8 : start + 24]
            value = str(uuid.UUID(bytes_le=data)).upper()
            unique = data.strip(b"\x00") and data.strip(b"\xff") and value not in _SHARED
            return value if unique else ""
        end = table.find(b"\x00\x00", start + length)  # hết phần chữ của khối
        if end < 0:
            break
        start = end + 2
    return ""


def _windows_guid() -> str:
    import winreg

    path = r"SOFTWARE\Microsoft\Cryptography"
    access = winreg.KEY_READ | winreg.KEY_WOW64_64KEY
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0, access) as key:
        return clean_uuid(winreg.QueryValueEx(key, "MachineGuid")[0])
