"""Tạo câu hỏi từ tệp PDF, Word: đọc bài giảng, xem và sửa câu nháp, lưu vào ngân hàng."""

from collections import Counter
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QEvent, QEventLoop, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QProgressBar,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.drafting import EXISTING, KINDS, Draft
from app.core.questions import LETTERS, LEVELS, Question, QuestionInput, content_key
from app.importers.lecture_file import SUFFIXES, Lecture, page_picture, read_lecture
from app.ui import dialogs, icons, theme
from app.ui.dialogs import OverlayDialog
from app.ui.forms import dialog_title, fill_filter, open_folder
from app.ui.pages.question_dialogs import QuestionDialog
from app.ui.table import (
    EmptyState,
    RowDelegate,
    RowModel,
    RowTable,
    paint_check,
    paint_pill,
    paint_two_lines,
)
from app.ui.widgets import SHADOW_MARGIN, PageHeader, Panel, button, label

COLUMNS = (
    ("STT", None, 56),
    ("Chọn", None, 70),
    ("Câu hỏi", None, 300),
    ("Loại", None, 112),
    ("Vị trí", None, 96),
)
CHECK, CONTENT, KIND = 1, 2, 3
KIND_ORDER = list(KINDS)


class ReadJob(QThread):
    """Đọc tài liệu ở luồng nền."""

    progress = Signal(int, int)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, parent, path: Path):
        super().__init__(parent)
        self._path = path

    def _advance(self, page: int, total: int) -> bool:
        self.progress.emit(page, total)
        return not self.isInterruptionRequested()

    def run(self) -> None:
        try:
            lecture = read_lecture(self._path, self._advance)
        except ValueError as error:
            self.failed.emit(str(error))
        except OSError:
            self.failed.emit("Không mở được tệp. Tệp có thể đã bị chuyển đi hoặc đang bị khóa.")
        else:
            if not self.isInterruptionRequested():
                self.done.emit(lecture)


class DraftDialog(QuestionDialog):
    """Sửa câu nháp trước khi đưa vào ngân hàng."""

    def __init__(self, parent, repository, draft: Draft, topic: str):
        item = draft.item
        values = {name: getattr(item, name) for name in QuestionInput.__dataclass_fields__}
        question = Question(**{**values, "topic": item.topic or topic})
        super().__init__(parent, repository, [], question)
        self.approved.hide()
        self.result_item: QuestionInput | None = None

    def store(self, item: QuestionInput, status: str) -> None:
        self.result_item = item


class PageDialog(OverlayDialog):
    """Hình trang tài liệu để đối chiếu."""

    def __init__(self, parent, path: Path, page: int):
        super().__init__(parent, 820)
        self.setWindowTitle("Trang nguồn")
        dialog_title(self.body, f"Trang {page}", path.name)
        width = 720
        ratio = parent.devicePixelRatioF()
        picture = page_picture(path, page, round(width * ratio))
        height, across = picture.shape[:2]
        image = QImage(picture.tobytes(), across, height, across * 3, QImage.Format.Format_RGB888)
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(ratio)
        view = label("", "page")
        view.setPixmap(pixmap)
        area = QScrollArea()
        area.setWidget(view)
        area.setFixedHeight(parent.window().height() - 250)
        self.body.addWidget(area)
        foot = QHBoxLayout()
        foot.addStretch()
        close = button("Đóng", kind="primary", on_click=self.accept)
        close.setDefault(True)
        foot.addWidget(close)
        self.body.addLayout(foot)


class PassageDialog(OverlayDialog):
    """Các đoạn quanh chỗ lấy câu trong tệp Word, đoạn nguồn được tô nền."""

    AROUND = 6

    def __init__(self, parent, lecture: Lecture, draft: Draft):
        super().__init__(parent, 760)
        self.setWindowTitle("Chỗ lấy câu")
        dialog_title(self.body, draft.place.capitalize(), lecture.path.name)
        wanted = content_key(draft.source_text or draft.item.content)
        near = [n for n, line in enumerate(lecture.lines) if line.page == draft.page]
        found = [n for n in near if wanted in content_key(lecture.lines[n].text)] or near[:1]
        start = max(0, found[0] - self.AROUND)
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 10, 0)
        column.setSpacing(4)
        marked = None
        for number, line in enumerate(lecture.lines[start : found[0] + self.AROUND + 1], start):
            text = label(line.text, "passage" if number in found else "option-text", wrap=True)
            text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            column.addWidget(text)
            marked = text if number in found else marked
        column.addStretch()
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.area.setWidget(content)
        self.area.setFixedHeight(min(440, parent.window().height() - 250))
        self.body.addWidget(self.area)
        QTimer.singleShot(0, self, lambda: self.area.ensureWidgetVisible(marked, 0, 120))
        foot = QHBoxLayout()
        foot.addStretch()
        close = button("Đóng", kind="primary", on_click=self.accept)
        close.setDefault(True)
        foot.addWidget(close)
        self.body.addLayout(foot)


class DraftDelegate(RowDelegate):
    row_height = 58
    toggled = Signal(int)

    def __init__(self):
        super().__init__()
        self.checked: set[int] = set()

    @staticmethod
    def _is_actions(index) -> bool:
        return False

    def paint_cell(self, painter: QPainter, option, index, draft: Draft) -> None:
        area = option.rect.adjusted(12, 0, -8, 0)
        if index.column() == CHECK:
            paint_check(painter, area, draft.id in self.checked)
        elif index.column() == CONTENT:
            paint_two_lines(painter, area, index.data())
        elif index.column() == KIND:
            if draft.problems:
                paint_pill(painter, area, "Cần sửa", theme.WARNING, theme.WARNING_SOFT)
            elif draft.kind == EXISTING:
                paint_pill(painter, area, index.data(), theme.MOSS, theme.MOSS_SOFT)
            else:
                paint_pill(painter, area, index.data())
        else:
            painter.setPen(QColor(theme.TEXT_MUTED))
            painter.drawText(area, Qt.AlignmentFlag.AlignVCenter, index.data())

    def editorEvent(self, event, model, option, index) -> bool:
        if (
            event.type() == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
            and index.column() == CHECK
        ):
            self.toggled.emit(index.row())
            return True
        return False


class DraftView(QWidget):
    """Nội dung câu đang chọn, kèm nguyên văn câu trong tài liệu."""

    def __init__(self, *actions: QWidget):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 14, 18, 12)
        outer.setSpacing(10)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 8, 0)
        column.setSpacing(8)
        self.meta = label("", "group")
        column.addWidget(self.meta)
        self.content = label("", "label", wrap=True)
        column.addWidget(self.content)
        self.options = []
        for letter in LETTERS:
            frame = QFrame()
            row = QHBoxLayout(frame)
            row.setContentsMargins(8, 5, 10, 5)
            row.setSpacing(10)
            mark = label(letter, "letter")
            mark.setFixedSize(30, 30)
            mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
            text = label("", wrap=True)
            row.addWidget(mark)
            row.addWidget(text, 1)
            column.addWidget(frame)
            self.options.append((frame, mark, text))
        self.problem = label("", "error", wrap=True)
        column.addWidget(self.problem)
        self.source_title = label("Nguyên văn trong tài liệu", "group")
        self.source = label("", "muted", wrap=True)
        column.addWidget(self.source_title)
        column.addWidget(self.source)
        column.addStretch()
        self.area.setWidget(content)
        outer.addWidget(self.area, 1)
        row = QHBoxLayout()
        row.setSpacing(8)
        for action in actions:
            row.addWidget(action)
        row.addStretch()
        outer.addLayout(row)

    def show_draft(self, draft: Draft) -> None:
        item = draft.item
        self.meta.setText(f"{KINDS[draft.kind]}, {LEVELS[item.level].lower()}, {draft.place}")
        self.content.setText(item.content)
        for letter, value, widgets in zip(LETTERS, item.options, self.options, strict=True):
            correct = letter == item.answer
            roles = ("answer", "letter-on", "label") if correct else ("option", "letter", "")
            for widget, role in zip(widgets, roles, strict=True):
                widget.setProperty("role", role)
                widget.style().unpolish(widget)
                widget.style().polish(widget)
            widgets[2].setText(value)
        problems = draft.problems
        if not item.answer:
            text = "Tài liệu không ghi đáp án. Bấm Sửa để chọn đáp án đúng."
        else:
            text = ". ".join(problems)
        self.problem.setText(text if problems else "")
        self.problem.setVisible(bool(problems))
        self.source.setText(draft.source_text)
        self.source.setVisible(bool(draft.source_text))
        self.source_title.setVisible(bool(draft.source_text))
        self.area.verticalScrollBar().setValue(0)


class PdfPage(QWidget):
    back = Signal()
    open_questions = Signal()

    def __init__(self, repository):
        super().__init__()
        self.repo = repository
        self.lecture: Lecture | None = None
        self._drafts: list[Draft] = []
        self._job: ReadJob | None = None
        self.setAcceptDrops(True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 0, 4, 0)
        outer.setSpacing(0)
        self.pick_button = button("Chọn tệp", "file-up", "primary", self.pick)
        header = PageHeader(
            "Câu hỏi từ tài liệu",
            "Gợi ý câu nháp từ bài giảng, cán bộ xem lại và duyệt",
            button("Ngân hàng câu hỏi", "library-big", on_click=self.open_questions.emit),
            self.pick_button,
        )
        header.back.connect(self.back)
        outer.addWidget(header)

        panel = Panel(padding=0)
        panel.body.setSpacing(0)
        panel.body.setContentsMargins(*[SHADOW_MARGIN + 1] * 4)
        outer.addWidget(panel, 1)
        self.pages = QStackedWidget()
        panel.body.addWidget(self.pages)

        self.empty = EmptyState("pdf")
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(360)
        self.stop_button = button("Dừng", "x", on_click=self._stop)
        waiting = QWidget()
        column = QVBoxLayout(waiting)
        column.addStretch()
        self.reading = label("", "heading")
        center = Qt.AlignmentFlag.AlignCenter
        for widget in (self.reading, self.progress, self.stop_button):
            column.addWidget(widget, alignment=center)
            column.addSpacing(8)
        column.addStretch()
        self.waiting = waiting

        for widget in (self.empty, self.waiting, self._review_view()):
            self.pages.addWidget(widget)
        self._show_empty()

    def _review_view(self) -> QWidget:
        self.review = QWidget()
        column = QVBoxLayout(self.review)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(16, 12, 16, 10)
        top.setSpacing(10)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        self.file_name = label("", "label")
        self.note = label("", "muted", wrap=True)
        texts.addWidget(self.file_name)
        texts.addWidget(self.note)
        top.addLayout(texts, 1)
        self.kind_box = QComboBox()
        self.kind_box.setAccessibleName("Lọc theo loại câu")
        self.kind_box.currentIndexChanged.connect(self._apply)
        top.addWidget(self.kind_box)
        self.all_button = button("Chọn hết", "check", on_click=self.check_shown)
        top.addWidget(self.all_button)
        column.addLayout(top)

        middle = QHBoxLayout()
        middle.setSpacing(0)
        self.model = RowModel(
            COLUMNS,
            lambda row, d: (str(row + 1), "", d.item.content, KINDS[d.kind], d.place.capitalize()),
        )
        self.delegate = DraftDelegate()
        self.table = RowTable(self.model, self.delegate, CONTENT)
        self.table.setSelectionMode(RowTable.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setSortIndicatorShown(False)
        self.delegate.toggled.connect(self.toggle)
        self.table.opened.connect(lambda _: self.edit())
        self.table.selectionModel().selectionChanged.connect(self._show_current)
        QShortcut(
            QKeySequence(Qt.Key.Key_Space),
            self.table,
            lambda: self.toggle(self.table.currentIndex().row()),
            context=Qt.ShortcutContext.WidgetShortcut,
        )
        middle.addWidget(self.table, 11)
        divider = QFrame()
        divider.setProperty("role", "divider")
        divider.setFixedWidth(1)
        middle.addWidget(divider)
        self.view = DraftView(
            button("Sửa", "pencil", on_click=self.edit),
            button("Xem chỗ nguồn", "eye", on_click=self.show_source),
        )
        middle.addWidget(self.view, 9)
        column.addLayout(middle, 1)

        foot = QHBoxLayout()
        foot.setContentsMargins(20, 9, 16, 9)
        foot.setSpacing(10)
        self.status = label("", "muted")
        foot.addWidget(self.status, 1)
        foot.addWidget(label("Lưu vào chủ đề", "label"))
        self.topic = QComboBox()
        self.topic.setPlaceholderText("Chọn chủ đề")
        self.topic.setAccessibleName("Chủ đề")
        self.topic.setMinimumWidth(250)
        self.topic.currentIndexChanged.connect(self._refresh)
        foot.addWidget(self.topic)
        self.save_button = button("Lưu vào ngân hàng", "check", "primary", self.save)
        foot.addWidget(self.save_button)
        column.addLayout(foot)
        return self.review

    # --- Đọc tệp ---

    def on_show(self) -> None:
        current = self.topic.currentText()
        self.topic.blockSignals(True)
        self.topic.clear()
        for topic in self.repo.topics():
            self.topic.addItem(icons.icon(topic.icon, theme.MOSS), topic.name)
        self.topic.setCurrentIndex(self.topic.findText(current) if current else -1)
        self.topic.blockSignals(False)
        self._refresh()

    def reset(self) -> None:
        """Về mặc định: chưa mở tài liệu nào."""
        self.lecture = None
        self._drafts = []
        self.delegate.checked = set()
        self._fill_kinds()
        self.kind_box.setCurrentIndex(0)
        self.topic.setCurrentIndex(-1)
        self.table.restore()
        self._apply()
        self._show_empty()

    def may_leave(self) -> bool:
        if not self._job:
            return self.may_discard()
        text = "Phần mềm chưa đọc xong tài liệu này."
        if not dialogs.confirm(
            self, "leave", "Dừng đọc tài liệu?", text, "Dừng và rời trang", "Đọc tiếp"
        ):
            return False
        if self._job:
            self._stop()
            while self._job:
                QApplication.processEvents(QEventLoop.ProcessEventsFlag.WaitForMoreEvents)
            return True
        return self.may_discard()  # vừa đọc xong trong lúc hỏi

    def _show_empty(self) -> None:
        self.empty.set_text(
            "Chọn hoặc kéo thả tệp PDF, Word vào đây",
            "Nhận .pdf, .docx và .doc có chữ bôi đen được. Tệp chỉ gồm ảnh quét thì chưa đọc được.",
        )
        self.pages.setCurrentWidget(self.empty)

    def dragEnterEvent(self, event) -> None:
        if not self._job and self._dropped(event):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        event.acceptProposedAction()
        self.start(self._dropped(event))

    @staticmethod
    def _dropped(event) -> Path | None:
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls()]
        return next((path for path in paths if path.suffix.lower() in SUFFIXES), None)

    def pick(self) -> None:
        pattern = " ".join(f"*{suffix}" for suffix in SUFFIXES)
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn bài giảng", open_folder(), f"Tệp PDF, Word ({pattern})"
        )
        if path:
            self.start(Path(path))

    def may_discard(self) -> bool:
        """Hỏi trước khi bỏ các câu đã chọn mà chưa lưu."""
        count = len(self.delegate.checked)
        if not count:
            return True
        text = f"Còn {count} câu đã chọn nhưng chưa lưu vào ngân hàng."
        return dialogs.confirm(self, "leave", "Bỏ các câu này?", text, "Bỏ", "Quay lại")

    def start(self, path: Path) -> None:
        if self._job:
            return
        if not self.may_discard():
            return
        self.reading.setText(f"Đang đọc {path.name}")
        self.progress.setRange(0, 0)
        self.stop_button.setEnabled(True)
        self.pick_button.setEnabled(False)
        self.pages.setCurrentWidget(self.waiting)
        self._outcome = None
        self._job = ReadJob(self, path)
        self._job.progress.connect(self._advance)
        self._job.done.connect(self._keep)
        self._job.failed.connect(self._keep)
        self._job.finished.connect(self._finish)
        self._job.start()

    def _advance(self, page: int, total: int) -> None:
        self.progress.setRange(0, total)
        self.progress.setValue(page)

    def _keep(self, outcome: Lecture | str) -> None:
        self._outcome = outcome

    def _stop(self) -> None:
        self._job.requestInterruption()
        self.stop_button.setEnabled(False)

    def wait_for_job(self) -> None:
        """Dừng luồng đọc trước khi đóng phần mềm."""
        if self._job:
            self._job.requestInterruption()
            self._job.wait()

    def _finish(self) -> None:
        self._job = None
        self.pick_button.setEnabled(True)
        outcome = self._outcome
        if isinstance(outcome, Lecture) and outcome.drafts:
            self.show_lecture(outcome)
            return
        self._restore_view()
        if isinstance(outcome, Lecture):
            text = (
                "Đọc được chữ nhưng không thấy câu trắc nghiệm, mốc thời gian, số liệu hoặc "
                "khái niệm phù hợp để gợi ý."
            )
            if outcome.path.suffix.lower() == ".doc":
                text += " Nếu câu hỏi đánh số tự động, hãy lưu lại thành .docx rồi chọn tệp mới."
            dialogs.inform(self, "warning", "Chưa tạo được câu hỏi", text)
        elif outcome:
            dialogs.inform(self, "error", "Không đọc được tài liệu", outcome)

    def _restore_view(self) -> None:
        if self._drafts:
            self.pages.setCurrentWidget(self.review)
        else:
            self._show_empty()

    def show_lecture(self, lecture: Lecture) -> None:
        self.lecture = lecture
        known = {content_key(q.content) for q in self.repo.questions()}
        fresh = [d for d in lecture.drafts if content_key(d.item.content) not in known]
        self._drafts = fresh
        # Câu soạn sẵn có đáp án thì chọn trước, câu gợi ý để cán bộ tự chọn.
        self.delegate.checked = {d.id for d in fresh if d.kind == EXISTING and not d.problems}
        notes = [f"{lecture.count} {lecture.unit}, {len(lecture.drafts)} câu nháp."]
        if len(fresh) < len(lecture.drafts):
            notes.append(f"Bỏ qua {len(lecture.drafts) - len(fresh)} câu đã có trong ngân hàng.")
        if lecture.empty_pages:
            notes.append(f"{len(lecture.empty_pages)} trang chỉ có ảnh, không đọc được chữ.")
        if lecture.converted:
            notes.append("Đã đổi từ phông .VnTime, hãy kiểm tra kỹ dấu tiếng Việt.")
        self.file_name.setText(lecture.path.name)
        self.note.setText(" ".join(notes))
        self._fill_kinds()
        self.kind_box.setCurrentIndex(0)
        self._apply()
        if fresh:
            self.pages.setCurrentWidget(self.review)
            self.table.selectRow(0)
            self.table.setFocus()
        else:
            self._show_empty()
            text = "Mọi câu trong tài liệu này đã có trong ngân hàng."
            dialogs.inform(self, "info", "Không có câu mới", text)

    # --- Danh sách ---

    def _fill_kinds(self) -> None:
        counts = Counter(d.kind for d in self._drafts)
        items = [(f"{KINDS[k]} ({counts[k]})", k) for k in KIND_ORDER if counts[k]]
        fill_filter(self.kind_box, f"Tất cả ({len(self._drafts)})", items)

    def _apply(self) -> None:
        kind = self.kind_box.currentData()
        self.model.set_rows([d for d in self._drafts if kind is None or d.kind == kind])
        if self.model.rows:
            self.table.selectRow(0)
        self._refresh()

    def _refresh(self) -> None:
        count = len(self.delegate.checked)
        self.status.setText(f"Đã chọn {count} trên {len(self._drafts)} câu")
        self.save_button.setText(f"Lưu {count} câu vào ngân hàng" if count else "Lưu vào ngân hàng")
        self.save_button.setEnabled(count > 0)
        ready = {d.id for d in self.model.rows if not d.problems}
        whole = bool(ready) and ready <= self.delegate.checked
        self.all_button.setText("Bỏ chọn hết" if whole else "Chọn hết")
        self.all_button.setEnabled(bool(ready))
        self.table.viewport().update()

    @property
    def current(self) -> Draft | None:
        rows = self.table.selected()
        return rows[0] if rows else None

    def _show_current(self) -> None:
        if self.current:
            self.view.show_draft(self.current)

    def toggle(self, row: int) -> None:
        if not 0 <= row < len(self.model.rows):
            return
        draft = self.model.rows[row]
        self.table.selectRow(row)
        if draft.problems:
            dialogs.toast(self, "Câu này cần sửa trước khi chọn", "warning")
            return
        self.delegate.checked ^= {draft.id}
        self._refresh()

    def check_shown(self) -> None:
        ready = {d.id for d in self.model.rows if not d.problems}
        if ready <= self.delegate.checked:
            self.delegate.checked -= ready
        else:
            self.delegate.checked |= ready
        self._refresh()

    def edit(self) -> None:
        draft = self.current
        if not draft:
            return
        dialog = DraftDialog(self, self.repo, draft, self.topic.currentText())
        if not dialog.exec():
            return
        changed = replace(draft, item=dialog.result_item)
        self._drafts = [changed if d.id == draft.id else d for d in self._drafts]
        row = self.model.rows.index(draft)
        self.model.rows[row] = changed
        self.delegate.checked.add(draft.id)  # đã sửa tức là muốn giữ
        self.view.show_draft(changed)
        self._refresh()

    def show_source(self) -> None:
        if not self.current:
            return
        if self.lecture.lines:
            PassageDialog(self, self.lecture, self.current).exec()
            return
        try:
            dialog = PageDialog(self, self.lecture.path, self.current.page)
        except (OSError, ValueError):
            text = "Tệp PDF đã bị chuyển đi hoặc đổi tên."
            dialogs.inform(self, "error", "Không mở được trang nguồn", text)
            return
        dialog.exec()

    def save(self) -> None:
        topic = self.topic.currentText()
        chosen = [d for d in self._drafts if d.id in self.delegate.checked]
        if not topic and any(not d.item.topic for d in chosen):
            dialogs.toast(self, "Hãy chọn chủ đề để lưu", "warning")
            self.topic.showPopup()
            return
        items = [d.item if d.item.topic else replace(d.item, topic=topic) for d in chosen]
        saved = self.repo.add_missing(items)
        done = set(self.delegate.checked)
        self._drafts = [d for d in self._drafts if d.id not in done]
        self.delegate.checked = set()
        self._fill_kinds()
        self._apply()
        if not self._drafts:
            self._show_empty()
        text = f"{saved} câu đang ở trạng thái Chờ duyệt. Duyệt xong mới dùng để tạo đề được."
        if saved < len(items):
            text += f" Bỏ qua {len(items) - saved} câu đã có trong ngân hàng."
        if dialogs.confirm(self, "success", "Đã lưu câu hỏi", text, "Mở ngân hàng", "Làm tiếp"):
            self.open_questions.emit()
