"""Hộp thoại chấm phiếu: xem lại phiếu, sửa ô tô trên ảnh, gán ảnh cho người làm bài."""

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.core.exams import Exam, Paper
from app.core.grading import (
    ABSENT,
    BLANK,
    EXCELLENT,
    FAILED,
    GOOD,
    GRADES,
    PASSED,
    Result,
    count_correct,
    describe_doubt,
    format_score,
    score,
)
from app.core.questions import LETTERS
from app.sheet import layout as sl
from app.sheet import render
from app.sheet.reader import PAD, PX
from app.ui import dialogs, icons, theme
from app.ui.dialogs import OverlayDialog
from app.ui.forms import dialog_title
from app.ui.widgets import button, label

# xếp loại: (icon, màu chữ, màu nền)
GRADE_STYLES = {
    EXCELLENT: ("award", theme.SURFACE, theme.MOSS),
    GOOD: ("badge-check", theme.MOSS, theme.MOSS_SOFT),
    PASSED: ("circle-check", theme.ACCENT_DARK, theme.ACCENT_SOFT),
    FAILED: ("circle-x", theme.DANGER, theme.DANGER_SOFT),
}


def blank_sheet(exam: Exam, result: Result) -> QPixmap:
    """Phiếu trống đúng bố cục, dùng khi nhập tay hoặc khi mất ảnh chụp."""
    paper = Paper(result.id, result.number, result.full_name, result.unit, result.code)
    page = render.page_image(lambda canvas: render.draw_sheet(canvas, exam, paper), PX * 25.4)
    height = sl.layout_for(exam.question_count).height
    area = (sl.FRAME_LEFT - PAD, sl.FRAME_TOP - PAD, sl.FRAME_WIDTH + 2 * PAD, height + 2 * PAD)
    return QPixmap.fromImage(page.copy(*(round(value * PX) for value in area)))


def pixmap_from(image: np.ndarray) -> QPixmap:
    height, width = image.shape[:2]
    return QPixmap.fromImage(
        QImage(image.tobytes(), width, height, 3 * width, QImage.Format.Format_BGR888)
    )


class SheetView(QWidget):
    """Ảnh phiếu kèm dấu chấm bài. Bấm vào một ô để chọn, bấm lại để bỏ trống."""

    edited = Signal(int)

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._pixmap = QPixmap()
        self._scaled = QPixmap()
        self._layout = sl.LAYOUTS[0]
        self._hover: tuple[int, int] | None = None
        self.answers: list[str] = []
        self.key = ""
        self.doubts: set[int] = set()
        self.show_key = True  # nhập tay thì ẩn đáp án để không bị ảnh hưởng

    def set_sheet(self, pixmap: QPixmap, answers: str, key: str, doubts) -> None:
        self._pixmap = pixmap
        self._layout = sl.layout_for(len(key))
        self.answers = list(answers)
        self.key = key
        self.doubts = set(doubts)
        self._hover = None
        self._fit()

    @property
    def _scale(self) -> float:
        return self.width() / (sl.FRAME_WIDTH + 2 * PAD)

    def _fit(self) -> None:
        self.setFixedHeight(round((self._layout.height + 2 * PAD) * self._scale))
        ratio = self.devicePixelRatioF()
        self._scaled = self._pixmap.scaled(
            self.size() * ratio,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._scaled.setDevicePixelRatio(ratio)
        self.update()

    def resizeEvent(self, event) -> None:
        if event.size().width() != event.oldSize().width():
            self._fit()
        super().resizeEvent(event)

    def center(self, question: int, option: int) -> QPointF:
        """Tâm ô trên màn hình, `question` tính từ 0."""
        x, y = self._layout.bubble(question, option)
        return QPointF((x + PAD) * self._scale, (y + PAD) * self._scale)

    def _hit(self, position: QPointF) -> tuple[int, int] | None:
        reach = sl.ROW_STEP / 2 * self._scale
        for question in range(len(self.key)):
            for option in range(len(LETTERS)):
                offset = self.center(question, option) - position
                if abs(offset.x()) < reach and abs(offset.y()) < reach:
                    return question, option
        return None

    def mouseMoveEvent(self, event) -> None:
        hover = self._hit(event.position())
        if hover != self._hover:
            self._hover = hover
            shape = Qt.CursorShape.PointingHandCursor if hover else Qt.CursorShape.ArrowCursor
            self.setCursor(shape)
            self.update()

    def leaveEvent(self, event) -> None:
        self._hover = None
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        hit = self._hit(event.position())
        if hit and event.button() == Qt.MouseButton.LeftButton:
            question, option = hit
            letter = LETTERS[option]
            self.answers[question] = BLANK if self.answers[question] == letter else letter
            self.doubts.discard(question + 1)
            self.update()
            self.edited.emit(question + 1)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.drawPixmap(0, 0, self._scaled)
        s = self._scale
        radius = (sl.BUBBLE_RADIUS + 0.7) * s
        for question, (answer, right) in enumerate(zip(self.answers, self.key, strict=True)):
            if question + 1 in self.doubts:
                first, last = self.center(question, 0), self.center(question, 3)
                area = QRectF(first, last).adjusted(-15 * s, -4 * s, 4.6 * s, 4 * s)
                color = QColor(theme.WARNING)
                painter.setPen(QPen(color, 1.5))
                color.setAlpha(45)
                painter.setBrush(color)
                painter.drawRoundedRect(area, 6, 6)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if answer != right and self.show_key:
                painter.setPen(QPen(QColor(theme.MOSS), 1.8, Qt.PenStyle.DashLine))
                painter.drawEllipse(self.center(question, LETTERS.index(right)), radius, radius)
            if answer in LETTERS:
                color = theme.MOSS if answer == right else theme.DANGER
                if not self.show_key:
                    color = theme.ACCENT_DARK
                painter.setPen(QPen(QColor(color), 3))
                painter.drawEllipse(self.center(question, LETTERS.index(answer)), radius, radius)
        if self._hover:
            color = QColor(theme.ACCENT)
            color.setAlpha(90)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(self.center(*self._hover), radius, radius)


class ResultDialog(OverlayDialog):
    """Xem phiếu, sửa câu đọc sai rồi duyệt. Dùng cả để nhập tay khi không có ảnh.

    `approving` là đang duyệt lần lượt các phiếu vừa đọc: có danh sách người bên trái,
    duyệt xong một người thì sang người tiếp theo chưa duyệt.
    """

    LIST_WIDTH = 210

    def __init__(
        self,
        parent,
        repository,
        exam: Exam,
        results: list[Result],
        index: int,
        approving: bool = False,
    ):
        super().__init__(parent, 1080 + (self.LIST_WIDTH if approving else 0), padding=20)
        self.repo = repository
        self.exam = exam
        self.results = list(results)
        self.index = index
        self.approving = approving
        self.approved: set[int] = set()
        self.changed = False
        self._dirty = False
        self.setWindowTitle("Duyệt phiếu" if approving else "Xem lại phiếu")
        columns = QHBoxLayout()
        columns.setSpacing(18)
        height = min(620, parent.window().height() - 120)
        self.people = QListWidget()
        self.people.setFixedSize(self.LIST_WIDTH - 18, height)
        self.people.setAccessibleName("Danh sách phiếu cần duyệt")
        for result in self.results if approving else ():
            self.people.addItem(result.full_name)
        self.people.setVisible(approving and parent.window().width() >= 1240)
        self.people.currentRowChanged.connect(self._pick)
        columns.addWidget(self.people)
        self.view = SheetView()
        self.view.edited.connect(self._edited)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        inner = QVBoxLayout(holder)
        inner.setContentsMargins(0, 0, 6, 0)
        inner.addWidget(self.view)
        inner.addStretch()
        self.area.setWidget(holder)
        self.area.setFixedHeight(height)
        columns.addWidget(self.area, 1)

        side = QWidget()
        side.setFixedWidth(300)
        right = QVBoxLayout(side)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(6)
        top = QHBoxLayout()
        self.position = label("", "muted")
        top.addWidget(self.position)
        top.addStretch()
        self.previous = button("", "arrow-left", "icon", lambda: self._go(-1), "Phiếu trước")
        self.next = button("", "arrow-right", "icon", lambda: self._go(1), "Phiếu sau")
        top.addWidget(self.previous)
        top.addWidget(self.next)
        right.addLayout(top)
        self.name = label("", "title", wrap=True)
        self.info = label("", "muted", wrap=True)
        right.addWidget(self.name)
        right.addWidget(self.info)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.score = label("", "display")
        self.grade = label("", "chip")
        row.addWidget(self.score)
        row.addWidget(self.grade, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch()
        right.addLayout(row)
        self.correct = label("")
        right.addWidget(self.correct)
        right.addSpacing(4)
        self.doubt_title = label("", "group", wrap=True)
        right.addWidget(self.doubt_title)
        self.doubt_list = QListWidget()
        self.doubt_list.itemClicked.connect(self._reveal)
        self.doubt_list.itemActivated.connect(self._reveal)
        right.addWidget(self.doubt_list, 1)
        self.guide = label("", "muted", wrap=True)
        right.addWidget(self.guide)
        self.confirm_button = button("Duyệt", "check", "primary", self.confirm)
        self.confirm_button.setDefault(True)
        right.addWidget(self.confirm_button)
        right.addWidget(button("Đóng", on_click=self.reject))
        columns.addWidget(side)
        self.body.addLayout(columns)
        self._load()

    @property
    def current(self) -> Result:
        return self.results[self.index]

    def _load(self) -> None:
        result = self.current
        self._dirty = False
        path = self.repo.image_path(result.id)
        pixmap = QPixmap(str(path)) if path.exists() else QPixmap()
        self.has_image = not pixmap.isNull()
        if not self.has_image:
            pixmap = blank_sheet(self.exam, result)
        manual = result.status == ABSENT
        self.view.show_key = not manual
        self.guide.setText(
            "Bấm vào ô trên phiếu để nhập câu trả lời, bấm lại để bỏ. Điểm hiện sau khi duyệt."
            if manual
            else "Bấm vào ô trên phiếu để sửa. "
            "Vòng xanh là đúng, vòng đỏ là sai, nét đứt là đáp án."
        )
        key = self.repo.key(result.id)
        answers = result.answers or BLANK * len(key)
        self.view.set_sheet(pixmap, answers, key, result.doubts)
        self.area.verticalScrollBar().setValue(0)
        position = f"Phiếu {self.index + 1} / {len(self.results)}"
        if self.approving:
            position += f", đã duyệt {len(self.approved)}"
            self._mark_people()
        self.position.setText(position)
        self.previous.setEnabled(self.index > 0)
        self.next.setEnabled(self.index < len(self.results) - 1)
        self.name.setText(result.full_name)
        text = f"{result.unit}, mã đề {result.code}"
        if manual:
            text += "\nChưa có ảnh, nhập tay theo phiếu giấy"
        elif not self.has_image:
            text += "\nKhông có ảnh chụp của phiếu này"
        self.info.setText(text)
        last = self._following() is None
        self.confirm_button.setText("Duyệt" if last else "Duyệt, sang phiếu sau")
        self._refresh()

    def _refresh(self) -> None:
        answers, key = "".join(self.view.answers), self.view.key
        correct = count_correct(answers, key)
        value = score(correct, len(key))
        grade = self.exam.thresholds.grade(value)
        self.score.setText(format_score(value))
        self.grade.setText(GRADES[grade])
        self.grade.setProperty("role", "chip-error" if grade == FAILED else "chip")
        self.grade.style().unpolish(self.grade)
        self.grade.style().polish(self.grade)
        manual = not self.view.show_key
        self.score.setVisible(not manual)
        self.grade.setVisible(not manual)
        self.confirm_button.setEnabled(not manual or self._dirty)
        blank = answers.count(BLANK)
        extra = f", bỏ trống {blank}" if blank else ""
        text = f"Đúng {correct} trên {len(key)} câu{extra}"
        if manual:
            text = f"Đã nhập {len(key) - blank} trên {len(key)} câu"
        self.correct.setText(text)
        doubts = sorted(self.view.doubts)
        self.doubt_title.setText(f"{len(doubts)} câu cần nhìn lại" if doubts else "")
        self.doubt_list.clear()
        for number in doubts:
            item = QListWidgetItem(
                icons.icon("triangle-alert", theme.WARNING),
                f"Câu {number}: {describe_doubt(answers[number - 1])}",
            )
            item.setData(Qt.ItemDataRole.UserRole, number)
            self.doubt_list.addItem(item)

    def _reveal(self, item: QListWidgetItem) -> None:
        point = self.view.center(item.data(Qt.ItemDataRole.UserRole) - 1, 0)
        self.area.ensureVisible(0, round(point.y()), 0, self.area.height() // 3)

    def _edited(self, _question: int) -> None:
        self._dirty = True
        self._refresh()

    def _may_leave(self) -> bool:
        return not self._dirty or dialogs.confirm(
            self,
            "warning",
            "Bỏ các sửa đổi?",
            "Các ô vừa sửa trên phiếu này chưa được duyệt.",
            "Bỏ sửa đổi",
            "Ở lại",
        )

    def _go(self, step: int) -> None:
        self._show(self.index + step)

    def _pick(self, row: int) -> None:
        if row != self.index:
            self._show(row)

    def _show(self, index: int) -> None:
        if 0 <= index < len(self.results) and self._may_leave():
            self.index = index
            self._load()
        elif self.approving:
            self._mark_people()  # người dùng chọn ở lại, trả dòng đang chọn về chỗ cũ

    def _following(self) -> int | None:
        """Phiếu mở tiếp sau khi duyệt phiếu này."""
        rest = [*range(self.index + 1, len(self.results))]
        if self.approving:
            rest += range(self.index)
            rest = [n for n in rest if self.results[n].id not in self.approved]
        return rest[0] if rest else None

    def _mark_people(self) -> None:
        self.people.blockSignals(True)
        for row, result in enumerate(self.results):
            item = self.people.item(row)
            if result.id in self.approved:
                item.setIcon(icons.icon("circle-check", theme.MOSS))
                item.setToolTip("Đã duyệt")
            elif result.doubts:
                item.setIcon(icons.icon("triangle-alert", theme.WARNING))
                item.setToolTip(f"Chờ duyệt, {len(result.doubts)} câu cần nhìn lại")
            else:
                item.setIcon(icons.icon("file-image", theme.TEXT_MUTED))
                item.setToolTip("Chờ duyệt")
        self.people.setCurrentRow(self.index)
        self.people.blockSignals(False)

    def confirm(self) -> None:
        self.repo.save(self.current.id, "".join(self.view.answers))
        self.results[self.index] = self.repo.result(self.current.id)
        self.changed = True
        self._dirty = False
        self.approved.add(self.current.id)
        following = self._following()
        if following is None:
            self.accept()
        else:
            self._show(following)

    def reject(self) -> None:
        if self._may_leave():
            super().reject()


class AssignDialog(OverlayDialog):
    """Ảnh đọc được ô tô nhưng không đọc được QR: cán bộ chọn người theo tên in trên phiếu."""

    def __init__(self, parent, name: str, image: np.ndarray, exam: Exam, results: list[Result]):
        super().__init__(parent, 680)
        self._results = results
        self.setWindowTitle("Chọn người làm bài")
        text = f"Ảnh {name} rõ ô tô nhưng không đọc được mã QR. Hãy chọn đúng tên in trên phiếu."
        dialog_title(self.body, "Phiếu này của ai?", text)
        # Chỉ cần phần đầu phiếu, nơi có tên, đơn vị, mã đề và số phiếu.
        top = image[: round((sl.HEADER_BOTTOM + PAD) * PX)]
        picture = QLabel()
        picture.setProperty("role", "page")
        width = min(620, parent.window().width() - 140)
        picture.setPixmap(
            pixmap_from(top).scaledToWidth(width, Qt.TransformationMode.SmoothTransformation)
        )
        self.body.addWidget(picture, alignment=Qt.AlignmentFlag.AlignCenter)
        self.body.addWidget(label(f"Người dự đợt {exam.name}", "label", wrap=True))
        self.box = QComboBox()
        self.box.setAccessibleName("Người làm bài")
        self.box.setMaxVisibleItems(10)
        self.box.setPlaceholderText("Chọn người")
        for result in results:
            done = "" if result.status == ABSENT else " (đã có phiếu)"
            text = f"{result.number:03d}. {result.full_name}, {result.unit}, mã {result.code}{done}"
            self.box.addItem(text, result.id)
        self.box.setCurrentIndex(-1)
        self.body.addWidget(self.box)
        foot = QHBoxLayout()
        foot.addStretch()
        foot.addWidget(button("Bỏ qua ảnh này", on_click=self.reject))
        self.save = button("Gán cho người này", "user-check", "primary", self.accept)
        self.save.setEnabled(False)
        self.box.currentIndexChanged.connect(lambda index: self.save.setEnabled(index >= 0))
        foot.addWidget(self.save)
        self.body.addLayout(foot)

    @property
    def chosen(self) -> Result:
        return self._results[self.box.currentIndex()]

    def sizeHint(self) -> QSize:
        return QSize(680, 420)
