"""Tạo bài giảng giả để thử chức năng Tạo câu hỏi.

Chạy: python tools/fake_lecture.py TỆP.pdf (hoặc TỆP.docx)
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.demo.lecture import write_docx, write_pdf  # noqa: E402

if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication([])
    from app.ui import theme

    theme.apply(app)
    target = Path(sys.argv[1])
    (write_docx if target.suffix.lower() == ".docx" else write_pdf)(target)
    print(f"Đã tạo {target}")
