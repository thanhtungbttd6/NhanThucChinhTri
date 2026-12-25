"""Hộp thoại của ngân hàng câu hỏi: xem và duyệt, soạn, chủ đề, nhập Excel."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.core.questions import (
    APPROVED,
    DRAFT,
    FIELD_LABELS,
    LETTERS,
    LEVELS,
    MAX_LENGTHS,
    OPTION_FIELDS,
    STATUSES,
    Question,
    QuestionInput,
    content_key,
)
from app.importers.question_excel import QuestionRow, read_questions, write_template
from app.ui import dialogs, icons, theme
from app.ui.dialogs import OverlayDialog
from app.ui.forms import (
    NameEntry,
    NamesDialog,
    PreviewModel,
    dialog_title,
    pick_excel,
    preview_table,
    save_template,
    set_invalid,
)
from app.ui.widgets import button, label


def _scroll_area(height: int) -> tuple[QScrollArea, QVBoxLayout]:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    area.setFixedHeight(height)
    content = QWidget()
    layout = QVBoxLayout(content)
    layout.setContentsMargins(2, 0, 12, 0)
    layout.setSpacing(8)
    area.setWidget(content)
    return area, layout


class QuestionViewDialog(OverlayDialog):
    """Xem từng câu, duyệt lần lượt trong danh sách đang hiện."""

    def __init__(self, parent, repository, questions: list[Question], index: int):
        super().__init__(parent, 780)
        self.repo = repository
        self.questions = list(questions)
        self.index = index
        self.changed = False
        self.edit_requested = False
        self.setWindowTitle("Xem câu hỏi")

        top = QHBoxLayout()
        self.chips = [label("", "chip") for _ in range(2)]
        for chip in self.chips:
            top.addWidget(chip, 0, Qt.AlignmentFlag.AlignVCenter)
        self.status_icon = QLabel()
        self.status_text = label("", "label")
        top.addSpacing(4)
        top.addWidget(self.status_icon)
        top.addWidget(self.status_text)
        top.addStretch()
        self.position = label("", "muted")
        top.addWidget(self.position)
        self.previous = button("", "arrow-left", "icon", lambda: self._go(-1), "Câu trước")
        self.next = button("", "arrow-right", "icon", lambda: self._go(1), "Câu sau")
        top.addWidget(self.previous)
        top.addWidget(self.next)
        self.body.addLayout(top)

        self.area, content = _scroll_area(min(430, parent.window().height() - 230))
        self.body.addWidget(self.area)
        self.content = label("", "heading", wrap=True)
        content.addWidget(self.content)
        content.addSpacing(2)
        self.options = []
        for letter in LETTERS:
            frame = QFrame()
            row = QHBoxLayout(frame)
            row.setContentsMargins(10, 7, 12, 7)
            row.setSpacing(12)
            mark = label(letter, "letter")
            mark.setFixedSize(30, 30)
            mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
            text = label("", wrap=True)
            note = label("Đáp án đúng", "group")
            row.addWidget(mark)
            row.addWidget(text, 1)
            row.addWidget(note)
            content.addWidget(frame)
            self.options.append((frame, mark, text, note))
        content.addSpacing(4)
        self.explanation = label("", wrap=True)
        self.source = label("", "muted", wrap=True)
        self.source.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.titles = [label("Giải thích", "group"), label("Nguồn", "group")]
        for title, text in zip(self.titles, (self.explanation, self.source), strict=True):
            content.addWidget(title)
            content.addWidget(text)
        content.addStretch()

        foot = QHBoxLayout()
        foot.addWidget(button("Sửa câu này", "pencil", on_click=self._edit))
        foot.addStretch()
        foot.addWidget(button("Đóng", on_click=self.reject))
        self.toggle = button("Duyệt", "badge-check", "primary", self._toggle)
        self.toggle.setDefault(True)
        foot.addWidget(self.toggle)
        self.body.addLayout(foot)
        for key, step in ((Qt.Key.Key_Left, -1), (Qt.Key.Key_Right, 1)):
            QShortcut(QKeySequence(key), self, lambda step=step: self._go(step))
        self._show()
        self.toggle.setFocus()

    @property
    def current(self) -> Question:
        return self.questions[self.index]

    def _show(self) -> None:
        question = self.current
        self.chips[0].setText(question.topic)
        self.chips[1].setText(LEVELS[question.level])
        name, color = (
            ("circle-check", theme.MOSS) if question.approved else ("clock", theme.WARNING)
        )
        self.status_icon.setPixmap(icons.pixmap(name, color, 18))
        self.status_text.setText(STATUSES[question.status])
        self.position.setText(f"Câu {self.index + 1} / {len(self.questions)}")
        self.previous.setEnabled(self.index > 0)
        self.next.setEnabled(self.index < len(self.questions) - 1)
        self.content.setText(question.content)
        for letter, value, (frame, mark, text, note) in zip(
            LETTERS, question.options, self.options, strict=True
        ):
            correct = letter == question.answer
            for widget, role in (
                (frame, "answer" if correct else "option"),
                (mark, "letter-on" if correct else "letter"),
                (text, "label" if correct else ""),
            ):
                widget.setProperty("role", role)
                widget.style().unpolish(widget)
                widget.style().polish(widget)
            text.setText(value)
            note.setVisible(correct)
        self.explanation.setText(question.explanation)
        self.source.setText("\n".join(filter(None, (question.source, question.source_url))))
        for title, text in zip(self.titles, (self.explanation, self.source), strict=True):
            title.setVisible(bool(text.text()))
            text.setVisible(bool(text.text()))
        last = self.index == len(self.questions) - 1
        if question.approved:
            self.toggle.setText("Bỏ duyệt")
        else:
            self.toggle.setText("Duyệt" if last else "Duyệt, sang câu sau")
        self.area.verticalScrollBar().setValue(0)

    def _go(self, step: int) -> None:
        if 0 <= self.index + step < len(self.questions):
            self.index += step
            self._show()

    def _toggle(self) -> None:
        question = self.current
        status = DRAFT if question.approved else APPROVED
        self.repo.set_status([question.id], status)
        self.changed = True
        values = {name: getattr(question, name) for name in Question.__dataclass_fields__}
        self.questions[self.index] = Question(**{**values, "status": status})
        if status == APPROVED and self.index < len(self.questions) - 1:
            self.index += 1
        self._show()

    def _edit(self) -> None:
        self.edit_requested = True
        self.accept()


class QuestionDialog(OverlayDialog):
    """Thêm hoặc sửa một câu hỏi."""

    def __init__(self, parent, repository, questions, question: Question | None, topic: str = ""):
        super().__init__(parent, 760)
        self.repo = repository
        self.question = question
        self._questions = questions
        self.saved_id: int | None = None
        self.setWindowTitle("Câu hỏi")
        self.body.setSpacing(8)
        dialog_title(
            self.body,
            "Sửa câu hỏi" if question else "Thêm câu hỏi",
            "Nhập đủ 4 phương án, bấm vào chữ cái của phương án đúng.",
        )
        area, form = _scroll_area(min(470, parent.window().height() - 270))
        self.body.addWidget(area)

        self.topic = QComboBox()
        for item in self.repo.topics():
            self.topic.addItem(icons.icon(item.icon, theme.MOSS), item.name)
        self.topic.setCurrentIndex(self.topic.findText(question.topic if question else topic))
        self.topic.setPlaceholderText("Chọn chủ đề")
        self.level = QComboBox()
        for number, name in LEVELS.items():
            self.level.addItem(name, number)
        if question:
            self.level.setCurrentIndex(self.level.findData(question.level))
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 2)
        for column, (text, widget) in enumerate(
            (("Chủ đề *", self.topic), ("Mức độ *", self.level))
        ):
            caption = label(text, "label")
            caption.setBuddy(widget)
            grid.addWidget(caption, 0, column)
            grid.addWidget(widget, 1, column)
        form.addLayout(grid)

        self.content = self._text_box(form, "Câu hỏi *", question.content if question else "")
        form.addWidget(label("Phương án trả lời *", "label"))
        self.choices = QButtonGroup(self)
        self.options: list[QLineEdit] = []
        for index, (letter, name) in enumerate(zip(LETTERS, OPTION_FIELDS, strict=True)):
            row = QHBoxLayout()
            row.setSpacing(10)
            choice = button(letter, kind="choice", tooltip=f"Chọn {letter} là đáp án đúng")
            choice.setCheckable(True)
            choice.setAutoDefault(False)
            self.choices.addButton(choice, index)
            edit = QLineEdit(getattr(question, name) if question else "")
            edit.setAccessibleName(FIELD_LABELS[name])
            edit.setPlaceholderText(FIELD_LABELS[name])
            edit.setMaxLength(MAX_LENGTHS[name])
            row.addWidget(choice)
            row.addWidget(edit, 1)
            form.addLayout(row)
            self.options.append(edit)
        if question and question.answer:
            self.choices.button(LETTERS.index(question.answer)).setChecked(True)
        self.explanation = self._text_box(
            form, "Giải thích", question.explanation if question else ""
        )
        self.source = QLineEdit(question.source if question else "")
        self.source.setPlaceholderText("Ví dụ: Điều lệ Đảng, Điều 4")
        self.source_url = QLineEdit(question.source_url if question else "")
        self.source_url.setPlaceholderText("Địa chỉ trang web, có thể để trống")
        for text, widget, limit in (
            ("Nguồn", self.source, MAX_LENGTHS["source"]),
            ("Liên kết nguồn", self.source_url, MAX_LENGTHS["source_url"]),
        ):
            caption = label(text, "label")
            caption.setBuddy(widget)
            widget.setMaxLength(limit)
            form.addWidget(caption)
            form.addWidget(widget)
        form.addStretch()

        self.error = label("", "error", wrap=True)
        self.error.hide()
        self.body.addWidget(self.error)
        foot = QHBoxLayout()
        self.approved = QCheckBox("Đã duyệt, được dùng để tạo đề")
        self.approved.setChecked(question.approved if question else True)
        foot.addWidget(self.approved)
        foot.addStretch()
        foot.addWidget(button("Hủy", on_click=self.reject))
        save = button("Lưu thay đổi" if question else "Thêm câu hỏi", "check", "primary", self.save)
        save.setDefault(True)
        foot.addWidget(save)
        self.body.addLayout(foot)
        self.content.setFocus()

    @staticmethod
    def _text_box(form: QVBoxLayout, title: str, text: str) -> QPlainTextEdit:
        box = QPlainTextEdit(text)
        box.setTabChangesFocus(True)
        box.setFixedHeight(66)
        caption = label(title, "label")
        caption.setBuddy(box)
        form.addWidget(caption)
        form.addWidget(box)
        return box

    def save(self) -> None:
        checked = self.choices.checkedId()
        item = QuestionInput.clean(
            topic=self.topic.currentText(),
            level=self.level.currentData(),
            content=self.content.toPlainText(),
            answer=LETTERS[checked] if checked >= 0 else "",
            explanation=self.explanation.toPlainText(),
            source=self.source.text(),
            source_url=self.source_url.text(),
            **{n: edit.text() for n, edit in zip(OPTION_FIELDS, self.options, strict=True)},
        )
        problems = item.errors()
        if checked < 0:
            problems["answer"] = "Chưa chọn đáp án đúng"
        widgets = {
            "topic": self.topic,
            "content": self.content,
            **dict(zip(OPTION_FIELDS, self.options, strict=True)),
            "explanation": self.explanation,
        }
        for name, widget in widgets.items():
            set_invalid(widget, name in problems)
        text = ". ".join(problems.values())
        if len(problems) > 2:
            text = "Hãy điền các ô viền đỏ và chọn đáp án đúng"
        self.error.setText(f"{text}." if text else "")
        self.error.setVisible(bool(problems))
        if problems:
            first = next((widgets[name] for name in widgets if name in problems), None)
            if first:
                first.setFocus()
            dialogs.sound.play("error")
            return
        own_id = self.question.id if self.question else None
        key = content_key(item.content)
        if any(q.id != own_id and content_key(q.content) == key for q in self._questions):
            text = "Ngân hàng đã có câu hỏi với nội dung này."
            if not dialogs.confirm(self, "warning", "Trùng câu hỏi", text, "Vẫn lưu", "Xem lại"):
                return
        self.store(item, APPROVED if self.approved.isChecked() else DRAFT)
        self.accept()

    def store(self, item: QuestionInput, status: str) -> None:
        """Ghi câu hỏi vào ngân hàng."""
        if self.question:
            self.repo.update(self.question.id, item, status)
            self.saved_id = self.question.id
        else:
            self.saved_id = self.repo.add(item, status)


class TopicsDialog(NamesDialog):
    """Thêm, đổi tên, xóa chủ đề."""

    title = "Chủ đề câu hỏi"
    guide = "Chủ đề dùng để phân loại câu hỏi và chọn số câu khi tạo đề."
    noun = "chủ đề"

    def entries(self) -> list[NameEntry]:
        return [
            NameEntry(t.id, t.name, t.icon, t.question_count, "câu") for t in self.repo.topics()
        ]

    def save_name(self, name: str, entry_id: int | None = None) -> None:
        self.repo.save_topic(name, entry_id)

    def delete_name(self, entry_id: int) -> None:
        self.repo.delete_topic(entry_id)

    def blocked(self, entry: NameEntry) -> str:
        return f"{entry.name} còn {entry.count} câu hỏi. Hãy chuyển hoặc xóa câu hỏi trước."


def _preview_cells(row: QuestionRow) -> tuple[str, ...]:
    data = row.data
    return data.content, data.topic, LEVELS.get(data.level, ""), data.answer


class QuestionImportDialog(OverlayDialog):
    """Nhập câu hỏi từ Excel, xem trước rồi mới ghi."""

    def __init__(self, parent, repository):
        super().__init__(parent, 940)
        self.repo = repository
        self.imported = 0
        self._path: Path | None = None
        self.setWindowTitle("Nhập câu hỏi từ Excel")
        dialog_title(
            self.body,
            "Nhập câu hỏi từ Excel",
            "Tải biểu mẫu, điền câu hỏi rồi chọn tệp để xem trước. "
            "Câu nhập vào ở trạng thái Chờ duyệt.",
        )
        row = QHBoxLayout()
        row.addWidget(button("Tải biểu mẫu", "file-down", on_click=self.save_template))
        row.addStretch()
        row.addWidget(button("Chọn tệp Excel", "file-spreadsheet", on_click=self.pick))
        self.body.addLayout(row)
        self.model = PreviewModel(("Câu hỏi", "Chủ đề", "Mức độ", "Đáp án"), _preview_cells)
        self.body.addWidget(preview_table(self.model, (330, 190, 100, 76), parent))
        foot = QHBoxLayout()
        self.status = label("", "muted", wrap=True)
        foot.addWidget(self.status, 1)
        foot.addWidget(button("Hủy", on_click=self.reject))
        self.import_button = button("Nhập", "check", "primary", self.commit)
        foot.addWidget(self.import_button)
        self.body.addLayout(foot)
        self._refresh()

    def _refresh(self) -> None:
        rows = self.model.rows
        good = sum(not row.errors for row in rows)
        bad = len(rows) - good
        self.import_button.setEnabled(good > 0)
        self.import_button.setText(f"Nhập {good} câu" if good else "Nhập")
        text = "Chưa chọn tệp."
        if rows:
            text = f"{self._path.name}: {good} câu hợp lệ"
            text += f", {bad} dòng lỗi sẽ bỏ qua." if bad else "."
        self.status.setText(text)

    def save_template(self) -> None:
        topics = [topic.name for topic in self.repo.topics()]
        save_template(self, "Bieu mau cau hoi.xlsx", lambda path: write_template(path, topics))

    def pick(self) -> None:
        path = pick_excel(self)
        if path:
            self.load(path)

    def load(self, path: Path) -> None:
        topics = [topic.name for topic in self.repo.topics()]
        try:
            rows = read_questions(path, topics, [q.content for q in self.repo.questions()])
        except ValueError as error:
            self._path = None
            self.model.set_rows([])
            self._refresh()
            dialogs.inform(self, "error", "Chưa đọc được câu hỏi", str(error))
            return
        self._path = path
        self.model.set_rows(rows)
        self._refresh()

    def commit(self) -> None:
        self.imported = self.repo.add_many(row.data for row in self.model.rows if not row.errors)
        self.accept()
