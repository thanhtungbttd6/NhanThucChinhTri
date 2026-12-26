"""Cửa sổ chính và chuyển trang."""

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app import APP_NAME
from app.data.database import Database
from app.data.exam_repository import ExamRepository
from app.data.question_repository import QuestionRepository
from app.data.result_repository import ResultRepository
from app.data.roster_repository import RosterRepository
from app.paths import ASSETS
from app.ui import dialogs, icons, sound, theme
from app.ui.pages.exam_editor import ExamEditorPage
from app.ui.pages.exams import ExamsPage
from app.ui.pages.home import FEATURES, HomePage
from app.ui.pages.pdf import PdfPage
from app.ui.pages.questions import QuestionsPage
from app.ui.pages.scan import ScanPage
from app.ui.pages.settings import SettingsPage
from app.ui.pages.soldiers import SoldiersPage
from app.ui.pages.stats import StatsPage
from app.ui.pages.welcome import WelcomePage
from app.ui.widgets import PageHeader, button


class MainWindow(QWidget):
    """`demo` là đang xem dữ liệu mẫu, nút nhỏ ở góc trên bên phải dùng để chuyển dữ liệu."""

    switch_data = Signal(bool, bool)  # (mở dữ liệu mẫu, tạo lại từ đầu)

    def __init__(self, database: Database, demo: bool = False):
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
        exams = ExamRepository(database)
        results = ResultRepository(database)
        self.home = HomePage(roster, questions, exams)
        self.soldiers = SoldiersPage(roster, exams, results)
        self.questions = QuestionsPage(questions)
        self.pdf = PdfPage(questions)
        self.exams = ExamsPage(exams)
        self.exam_editor = ExamEditorPage(database, exams, questions, roster)
        self.scan = ScanPage(exams, results)
        self.stats = StatsPage(exams, results)
        self.settings = SettingsPage(database, exams, lambda: self.scan.busy, demo)
        self._features = {
            "soldiers": self.soldiers,
            "questions": self.questions,
            "pdf": self.pdf,
            "exam": self.exams,
            "scan": self.scan,
            "stats": self.stats,
            "settings": self.settings,
        }
        self.stack = QStackedWidget()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stack)
        for page in (self.welcome, self.home, *self._features.values(), self.exam_editor):
            self.stack.addWidget(page)

        self.welcome.start.connect(lambda: self.show_page(self.home))
        self.home.open_feature.connect(self.open_feature)
        self.settings.open_demo.connect(lambda fresh: self._switch(True, fresh))
        self.home.sound_button.toggled_sound.connect(
            lambda on: self.db.set_setting("sound", "1" if on else "0")
        )
        for page in self._features.values():
            page.back.connect(self._go_back)
        self.exams.create.connect(lambda: self.show_page(self.exam_editor))
        self.exams.grade.connect(self._grade_exam)
        self.scan.open_exams.connect(lambda: self.show_page(self.exams))
        self.scan.open_stats.connect(lambda exam_id: self.show_page(self.stats, exam_id=exam_id))
        self.stats.open_scan.connect(self._grade_exam)
        self.stats.open_exams.connect(lambda: self.show_page(self.exams))
        self.settings.restored.connect(self.exam_editor.discard)
        self.exam_editor.back.connect(lambda: self.show_page(self.exams))
        self.exam_editor.created.connect(self._exam_created)
        self.exam_editor.open_questions.connect(lambda: self._visit(self.questions))
        self.exam_editor.open_soldiers.connect(lambda: self._visit(self.soldiers))
        self.pdf.open_questions.connect(self._open_bank)
        self.data_switch = self._data_switch(demo)
        self._visiting = False  # đang ghé trang khác giữa lúc tạo đợt
        self._closing = False
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self._escape)
        self.welcome.on_show()

    def _data_switch(self, demo: bool) -> QPushButton:
        """Nút nhỏ ở góc trên bên phải để chuyển dữ liệu, không chiếm chỗ của trang."""
        tip = "Về dữ liệu của tôi" if demo else "Xem dữ liệu mẫu"
        switch = button("", "", "corner", lambda: self._switch(not demo), f"{tip} (Ctrl+D)")
        switch.setIcon(icons.icon("database", theme.ACCENT_DARK if demo else theme.TEXT_MUTED))
        switch.setIconSize(QSize(14, 14))
        switch.setFixedSize(24, 24)
        switch.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        switch.setParent(self)
        QShortcut(QKeySequence("Ctrl+D"), self, switch.click)
        return switch

    def resizeEvent(self, event) -> None:
        self.data_switch.move(self.width() - self.data_switch.width(), 0)
        super().resizeEvent(event)

    def _switch(self, demo: bool, fresh: bool = False) -> None:
        if self.scan.busy:
            text = "Phần mềm đang đọc ảnh phiếu. Hãy đợi đọc xong rồi chuyển."
            dialogs.inform(self, "warning", "Chưa chuyển được", text)
        elif self._may_leave() and (not fresh or self._confirm_fresh()):
            self.switch_data.emit(demo, fresh)

    def _confirm_fresh(self) -> bool:
        text = "Mọi thay đổi bạn làm trên dữ liệu mẫu sẽ mất. Dữ liệu của bạn không bị ảnh hưởng."
        return dialogs.confirm(self, "warning", "Tạo lại dữ liệu mẫu?", text, "Tạo lại")

    def _may_leave(self) -> bool:
        """Trang đang mở có việc dở thì hỏi. Từ chối thì ở lại."""
        page = self.exam_editor if self._visiting else self.stack.currentWidget()
        return page.may_leave() if hasattr(page, "may_leave") else True

    def force_close(self) -> None:
        """Đóng mà không hỏi, dùng khi đã hỏi rồi."""
        self._closing = True
        self.close()

    def closeEvent(self, event) -> None:
        if not self._closing and not self._may_leave():
            event.ignore()
            return
        self.scan.wait_for_job()
        self.pdf.wait_for_job()
        super().closeEvent(event)

    def _escape(self) -> None:
        page = self.stack.currentWidget()
        if page is self.exam_editor:
            page.leave()
        elif page not in (self.welcome, self.home):
            self._go_back()

    def _go_back(self) -> None:
        if self._visiting:
            self.show_page(self.exam_editor)
        elif self._may_leave():
            self.show_page(self.home)

    def _visit(self, page: QWidget) -> None:
        """Ghé trang khác giữa lúc tạo đợt, nút quay lại sẽ về đúng đợt đang tạo."""
        self.show_page(page)
        self._visiting = True
        page.findChild(PageHeader).set_back_text("Đợt đang tạo")

    def _open_bank(self) -> None:
        if self._may_leave():
            self.show_page(self.questions)

    def _grade_exam(self, exam_id: int) -> None:
        self.show_page(self.scan, exam_id=exam_id)

    def _exam_created(self, exam_id: int) -> None:
        self.show_page(self.exams)
        self.exams.announce(exam_id)

    def show_page(self, page: QWidget, **state) -> None:
        """Chuyển trang, ảnh trang cũ mờ dần phía trên.

        Trang mở ra luôn ở trạng thái mặc định, `state` là điều cần chọn sẵn cho trang đó.
        """
        cover = QLabel(self)
        cover.setPixmap(self.grab())
        cover.setGeometry(self.rect())
        cover.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        if self._visiting:
            self._visiting = False
            self.stack.currentWidget().findChild(PageHeader).set_back_text()
        if hasattr(page, "reset"):
            page.reset(**state)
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
