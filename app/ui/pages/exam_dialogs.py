"""Hộp thoại của đợt kiểm tra: xem chi tiết, đổi tên, tải tệp in."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QSize, QStandardPaths, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
)

from app.core.exams import MAX_NAME_LENGTH, Exam, Paper, Variant
from app.sheet import render
from app.ui import dialogs, theme
from app.ui.dialogs import OverlayDialog
from app.ui.forms import dialog_title, set_invalid
from app.ui.table import RowDelegate, RowModel, RowTable, paint_pill, paint_text
from app.ui.widgets import button, label


@dataclass(frozen=True)
class PrintFile:
    name: str
    title: str
    text: str
    checked: bool
    pages: Callable  # (bút vẽ, đợt, các mã đề, các bài, in hai mặt)


PRINT_FILES = (
    PrintFile(
        "De va phieu tung nguoi",
        "Đề và phiếu của từng người",
        "Mỗi người một bộ: phiếu trả lời rồi đến đề, có sẵn tên, đơn vị và mã đề",
        True,
        lambda c, exam, variants, papers, duplex: render.full_set_pages(
            c, exam, variants, papers, duplex
        ),
    ),
    PrintFile(
        "Phieu tra loi",
        "Riêng phiếu trả lời",
        "Mỗi người một trang có tên, đơn vị, mã đề và khung tô",
        False,
        lambda c, exam, variants, papers, duplex: render.sheets_pages(c, exam, papers),
    ),
    PrintFile(
        "De theo ma",
        "Riêng đề theo mã",
        "Mỗi mã đề một bản để phô tô, chỗ họ tên để trống",
        False,
        lambda c, exam, variants, papers, duplex: render.variant_pages(c, exam, variants, duplex),
    ),
    PrintFile(
        "Dap an",
        "Đáp án",
        "Bảng đáp án của tất cả mã đề, dành cho cán bộ chấm",
        True,
        lambda c, exam, variants, papers, duplex: render.answer_pages(c, exam, variants),
    ),
)


def folder_name(exam: Exam) -> str:
    """Tên thư mục hợp lệ trên Windows. Kèm mã đợt để hai đợt trùng tên không ghi đè nhau."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", exam.name)
    name = " ".join(name.split())[:60].rstrip(". ")
    return f"{name} ({exam.uid})"


class ExportJob(QThread):
    """Tạo các tệp PDF ở luồng nền để cửa sổ không bị đứng."""

    progress = Signal(str, int)
    failed = Signal(str)

    def __init__(self, parent, folder: Path, files, exam, variants, papers, duplex: bool):
        super().__init__(parent)
        self._folder = folder
        self._files = files
        self._data = (exam, variants, papers, duplex)
        self.ok = False

    def run(self) -> None:
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            for item in self._files:
                title = f"{self._data[0].name} - {item.title}"
                pages = self._counted(item)
                render.write_pdf(self._folder / f"{item.name}.pdf", title, pages)
            self.ok = True
        except PermissionError:
            self.failed.emit(
                "Tệp có thể đang mở ở phần mềm khác, hoặc thư mục không cho ghi. "
                "Hãy đóng tệp hoặc chọn thư mục khác rồi thử lại."
            )
        except OSError as error:
            self.failed.emit(f"Không ghi được tệp: {error.strerror or error}")

    def _counted(self, item: PrintFile):
        def pages(canvas):
            for number, page in enumerate(item.pages(canvas, *self._data), start=1):
                if number % 10 == 1:
                    self.progress.emit(item.title, number)
                yield page

        return pages


class ExportDialog(OverlayDialog):
    def __init__(self, parent, exam: Exam, variants: list[Variant], papers: list[Paper]):
        super().__init__(parent, 600)
        self._data = (exam, variants, papers)
        self._job: ExportJob | None = None
        self.folder: Path | None = None
        self.setWindowTitle("Tải tệp in")
        dialog_title(self.body, "Tải tệp để in", f"{exam.name}. Tệp PDF khổ A4.")
        self.checks: list[QCheckBox] = []
        for item in PRINT_FILES:
            check = QCheckBox(item.title)
            check.setChecked(item.checked)
            check.toggled.connect(self._refresh)
            self.body.addWidget(check)
            text = label(item.text, "muted", wrap=True)
            text.setContentsMargins(32, 0, 0, 4)
            self.body.addWidget(text)
            self.checks.append(check)
        self.duplex = QCheckBox("Sắp trang để in hai mặt")
        self.duplex.setToolTip("Phiếu trả lời nằm riêng một tờ, đề của mỗi người bắt đầu ở tờ mới")
        self.body.addSpacing(4)
        self.body.addWidget(self.duplex)
        self.status = label("Nên in ở cỡ thật (100%), khổ A4.", "muted", True)
        self.body.addWidget(self.status)
        foot = QHBoxLayout()
        foot.addStretch()
        self.cancel = button("Đóng", on_click=self.reject)
        self.save = button("Chọn nơi lưu", "file-down", "primary", self.pick)
        self.save.setDefault(True)
        foot.addWidget(self.cancel)
        foot.addWidget(self.save)
        self.body.addLayout(foot)
        self.save.setFocus()

    def _refresh(self) -> None:
        self.save.setEnabled(any(check.isChecked() for check in self.checks))

    def pick(self) -> None:
        documents = QStandardPaths.StandardLocation.DocumentsLocation
        start = QStandardPaths.writableLocation(documents)
        folder = QFileDialog.getExistingDirectory(self, "Chọn nơi lưu tệp in", start)
        if folder:
            self.export(Path(folder))

    def export(self, folder: Path) -> None:
        self.folder = folder / folder_name(self._data[0])
        files = [f for f, check in zip(PRINT_FILES, self.checks, strict=True) if check.isChecked()]
        self._job = ExportJob(self, self.folder, files, *self._data, self.duplex.isChecked())
        self._job.progress.connect(
            lambda title, page: self.status.setText(f"Đang tạo {title.lower()}, trang {page}…")
        )
        self._job.failed.connect(
            lambda text: dialogs.inform(self, "error", "Chưa tạo được tệp in", text)
        )
        self._job.finished.connect(self._finished)
        self._set_busy(True)
        self._job.start()

    def _set_busy(self, busy: bool) -> None:
        for widget in (*self.checks, self.duplex, self.save, self.cancel):
            widget.setEnabled(not busy)

    def _finished(self) -> None:
        ok = self._job.ok
        self._job = None
        self._set_busy(False)
        self.status.setText("Đã tạo xong." if ok else "Chưa tạo được tệp.")
        if ok:
            self.accept()

    def reject(self) -> None:
        if not self._job:  # đang ghi tệp thì chờ xong
            super().reject()


def export_exam(parent, repository, exam: Exam) -> None:
    dialog = ExportDialog(parent, exam, repository.variants(exam.id), repository.papers(exam.id))
    if dialog.exec() and dialogs.confirm(
        parent, "success", "Đã tạo tệp in", str(dialog.folder), "Mở thư mục", "Đóng"
    ):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(dialog.folder)))


class RenameDialog(OverlayDialog):
    def __init__(self, parent, repository, exam: Exam):
        super().__init__(parent, 460)
        self.repo = repository
        self.exam = exam
        self.setWindowTitle("Đổi tên đợt kiểm tra")
        text = "Tệp đã in không đổi. Muốn có tên mới trên giấy, hãy tải lại tệp in."
        dialog_title(self.body, "Đổi tên đợt kiểm tra", text)
        self.name = QLineEdit(exam.name)
        self.name.setMaxLength(MAX_NAME_LENGTH)
        self.name.setAccessibleName("Tên đợt kiểm tra")
        self.body.addWidget(self.name)
        self.error = label("", "error")
        self.body.addWidget(self.error)
        foot = QHBoxLayout()
        foot.addStretch()
        foot.addWidget(button("Hủy", on_click=self.reject))
        save = button("Lưu", "check", "primary", self.save)
        save.setDefault(True)
        foot.addWidget(save)
        self.body.addLayout(foot)
        self.name.selectAll()
        self.name.setFocus()

    def save(self) -> None:
        try:
            self.repo.rename(self.exam.id, self.name.text())
        except ValueError as error:
            self.error.setText(str(error))
            set_invalid(self.name, True)
            return
        self.accept()


PAPER_COLUMNS = (
    ("STT", None, 56),
    ("Họ và tên", None, 200),
    ("Đơn vị", None, 150),
    ("Mã đề", None, 84),
    ("", None, 12),
)


class PaperDelegate(RowDelegate):
    row_height = 42

    def paint_cell(self, painter, option, index, paper: Paper) -> None:
        area = option.rect.adjusted(12, 0, -8, 0)
        if index.column() == 3:
            paint_pill(painter, area, index.data(), theme.MOSS, theme.MOSS_SOFT)
        else:
            paint_text(painter, area, index.data())


class ExamViewDialog(OverlayDialog):
    """Thông tin đợt, người dự kèm mã đề và hình phiếu trả lời của người đang chọn."""

    def __init__(self, parent, repository, exam: Exam):
        super().__init__(parent, 960)
        self.exam = exam
        self.papers = repository.papers(exam.id)
        self.export_requested = False
        self.setWindowTitle(exam.name)
        parts = [f"ngày {exam.exam_date:%d/%m/%Y}", f"{exam.question_count} câu"]
        parts += [f"{exam.minutes} phút", f"{exam.participant_count} người"]
        if exam.unit:
            parts.insert(0, exam.unit)
        text = ", ".join(parts)
        dialog_title(self.body, exam.name, text[0].upper() + text[1:])
        height = min(480, parent.window().height() - 250)
        columns = QHBoxLayout()
        columns.setSpacing(20)
        self.model = RowModel(
            PAPER_COLUMNS, lambda row, p: (str(p.number), p.full_name, p.unit, p.code, "")
        )
        self.model.set_rows(self.papers)
        self.table = RowTable(self.model, PaperDelegate(), 1)
        self.table.horizontalHeader().setSortIndicatorShown(False)
        self.table.setSelectionMode(RowTable.SelectionMode.SingleSelection)
        self.table.setFixedHeight(height)
        columns.addWidget(self.table, 1)
        side = QVBoxLayout()
        self.preview = QLabel()
        self.preview.setProperty("role", "page")
        self.preview.setFixedSize(QSize(round(height / 297 * 210), height))
        self.preview.setScaledContents(True)
        side.addWidget(self.preview)
        columns.addLayout(side)
        self.body.addLayout(columns)
        foot = QHBoxLayout()
        foot.addWidget(label("Chọn một người để xem phiếu trả lời của người đó.", "muted"))
        foot.addStretch()
        foot.addWidget(button("Đóng", on_click=self.reject))
        export = button("Tải tệp in", "printer", "primary", self._export)
        export.setDefault(True)
        foot.addWidget(export)
        self.body.addLayout(foot)
        self.table.selectionModel().selectionChanged.connect(self._show_sheet)
        self.table.selectRow(0)

    def _show_sheet(self) -> None:
        chosen = self.table.selected()
        if chosen:
            image = render.page_image(
                lambda canvas: render.draw_sheet(canvas, self.exam, chosen[0]), 130
            )
            self.preview.setPixmap(QPixmap.fromImage(image))

    def _export(self) -> None:
        self.export_requested = True
        self.accept()
