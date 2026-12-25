import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from app.ui import theme


@pytest.fixture(scope="session")
def app():
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app
