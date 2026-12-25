"""Vị trí tài nguyên đóng kèm và thư mục dữ liệu trên máy."""

import sys
from pathlib import Path

from platformdirs import user_data_path

from app import APP_ID

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
ASSETS = ROOT / "assets"


def data_dir() -> Path:
    path = user_data_path(APP_ID, appauthor=False)
    path.mkdir(parents=True, exist_ok=True)
    return path
