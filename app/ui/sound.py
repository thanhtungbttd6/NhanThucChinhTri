"""Âm thanh giao diện. Dùng winsound có sẵn trên Windows, hệ khác thì im lặng."""

import sys

from app.paths import ASSETS

NAMES = ("welcome", "click", "open", "success", "info", "warning", "error", "delete")

_enabled = True


def set_enabled(value: bool) -> None:
    global _enabled
    _enabled = value


def is_enabled() -> bool:
    return _enabled


def play(name: str) -> None:
    if not _enabled or sys.platform != "win32":
        return
    import winsound

    try:
        winsound.PlaySound(
            str(ASSETS / "sounds" / f"{name}.wav"),
            winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
        )
    except RuntimeError:
        pass  # máy không có loa hoặc thiết bị âm thanh đang bận
