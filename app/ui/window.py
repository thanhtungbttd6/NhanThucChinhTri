"""Cửa sổ chính và chuyển trang."""

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QLabel,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app import APP_NAME
from app.data.database import Database
from app.data.question_repository import QuestionRepository
from app.data.roster_repository import RosterRepository
from app.paths import ASSETS
from app.ui import dialogs, sound
from app.ui.pages.home import FEATURES, HomePage
from app.ui.pages.questions import QuestionsPage
from app.ui.pages.soldiers import SoldiersPage
from app.ui.pages.welcome import WelcomePage


class MainWindow(QWidget):
    def __init__(self, database: Database):
        super().__init__()
        self.db = database
        self.setObjectName("window")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(str(ASSETS / "app.ico")))
        self.setMinimumSize(1000, 560)
        self.resize(1280, 760)
        sound.set_enabled(database.get_setting("sound", "1") == "1")

        roster = RosterRepository(database)
        self.welcome = WelcomePage()
        questions = QuestionRepository(database)
        self.home = HomePage(roster, questions)
        self.soldiers = SoldiersPage(roster)
        self.questions = QuestionsPage(questions)
        self._features = {"soldiers": self.soldiers, "questions": self.questions}
        self.stack = QStackedWidget()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stack)
        for page in (self.welcome, self.home, *self._features.values()):
            self.stack.addWidget(page)

        self.welcome.start.connect(lambda: self.show_page(self.home))
        self.home.open_feature.connect(self.open_feature)
        self.home.sound_button.toggled_sound.connect(
            lambda on: self.db.set_setting("sound", "1" if on else "0")
        )
        for page in self._features.values():
            page.back.connect(lambda: self.show_page(self.home))
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self._escape)
        self.welcome.on_show()

    def _escape(self) -> None:
        if self.stack.currentWidget() not in (self.welcome, self.home):
            self.show_page(self.home)

    def show_page(self, page: QWidget) -> None:
        """Chuyển trang, ảnh trang cũ mờ dần phía trên."""
        cover = QLabel(self)
        cover.setPixmap(self.grab())
        cover.setGeometry(self.rect())
        cover.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.stack.setCurrentWidget(page)
        page.on_show()
        cover.show()
        effect = QGraphicsOpacityEffect(cover)
        cover.setGraphicsEffect(effect)
        fade = QPropertyAnimation(effect, b"opacity", cover)
        fade.setDuration(180)
        fade.setStartValue(1.0)
        fade.setEndValue(0.0)
        fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        fade.finished.connect(cover.deleteLater)
        fade.start()

    def open_feature(self, key: str) -> None:
        if key in self._features:
            self.show_page(self._features[key])
            return
        title = next(name for k, name, *_ in FEATURES if k == key)
        dialogs.inform(
            self, "info", title, "Chức năng này đang được xây dựng và sẽ có ở bản cập nhật sau."
        )
