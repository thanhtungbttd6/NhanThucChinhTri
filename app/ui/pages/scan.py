"""Chấm phiếu: nhập ảnh, tự nhận người qua QR, xem kết quả từng đợt."""

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from PySide6.QtCore import QEventLoop, QRect, QRectF, QStandardPaths, Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QProgressBar,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.exams import Exam
from app.core.grading import (
    ABSENT,
    DONE,
    GRADES,
    RESULT_STATUSES,
    REVIEW,
    Marks,
    Result,
    format_score,
    grade_counts,
    read_marks,
)
from app.core.statistics import format_percent, summarize
from app.core.vietnamese import contains_words, name_key, text_key
from app.demo import PHOTOS
from app.sheet import layout as sl
from app.sheet.reader import SheetScan, load_pages, read_sheet
from app.ui import dialogs, icons, theme
from app.ui.forms import open_folder
from app.ui.pages.scan_dialogs import GRADE_STYLES, AssignDialog, ResultDialog
from app.ui.table import EmptyState, RowDelegate, RowModel, RowTable, paint_pill, paint_text
from app.ui.widgets import SHADOW_MARGIN, PageHeader, Panel, Tile, button, label

SUFFIXES = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff", ".pdf", ".heic", ".heif")

COLUMNS = (
    ("STT", None, 56),
    ("Họ và tên", "name", 200),
    ("Đơn vị", "unit", 132),
    ("Mã đề", "code", 84),
    ("Đúng", "correct", 84),
    ("Điểm", "score", 86),
    ("Xếp loại", "grade", 140),
    ("Trạng thái", "status", 216),
    ("Thao tác", None, 110),
)
NAME, SCORE, GRADE, STATUS = 1, 5, 6, 7
STATUS_STYLES = {
    ABSENT: ("file-image", theme.TEXT_MUTED),
    REVIEW: ("triangle-alert", theme.WARNING),
    DONE: ("circle-check", theme.MOSS),
}
SORT_KEYS = {
    "number": lambda r: r.number,
    "name": lambda r: name_key(r.full_name),
    "unit": lambda r: (text_key(r.unit), r.number),
    "code": lambda r: (r.code, r.number),
    "correct": lambda r: (r.status != ABSENT, r.correct),
    "score": lambda r: (r.status != ABSENT, r.correct),
    "grade": lambda r: (r.status != ABSENT, r.correct),
    "status": lambda r: (list(RESULT_STATUSES).index(r.status), r.number),
}


@dataclass(frozen=True)
class SheetPhoto:
    """Kết quả đọc một ảnh ở luồng nền. Có `error` thì ảnh không dùng được."""

    name: str
    scan: SheetScan | None = None
    jpeg: bytes = b""
    error: str = ""


class ScanJob(QThread):
    """Đọc từng ảnh một ở luồng nền để tiết kiệm bộ nhớ."""

    photo = Signal(object)
    file_done = Signal(int)

    def __init__(self, parent, paths: list[Path]):
        super().__init__(parent)
        self._paths = paths

    def run(self) -> None:
        for done, path in enumerate(self._paths, start=1):
            for photo in self._read(path):
                self.photo.emit(photo)
                if self.isInterruptionRequested():
                    return
            self.file_done.emit(done)

    @staticmethod
    def _read(path: Path):
        page = 0
        try:
            for page, image in enumerate(load_pages(path), start=1):
                name = f"{path.name}, trang {page}" if path.suffix.lower() == ".pdf" else path.name
                try:
                    scan = read_sheet(image)
                    yield SheetPhoto(name, scan, scan.jpeg())
                except ValueError as error:
                    yield SheetPhoto(name, error=str(error))
        except ValueError as error:
            yield SheetPhoto(path.name, error=str(error))
        except OSError:
            yield SheetPhoto(path.name, error="Không mở được tệp.")


class StatTile(Tile):
    """Số người ở một trạng thái hoặc một mức xếp loại, bấm để lọc."""

    def __init__(self, name: str, icon: str, color: str, background: str):
        super().__init__(name)
        self.name = name
        self.value = 0
        self._icon, self._color, self._background = icon, color, background
        self.setFixedHeight(56)

    def set_value(self, value: int) -> None:
        self.value = value
        self.setAccessibleDescription(f"{value} người")
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        rect = self.paint_frame(painter)
        circle = QRectF(rect.left() + 7, rect.center().y() - 15, 30, 30)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self._background))
        painter.drawEllipse(circle)
        icons.paint_icon(painter, self._icon, circle.adjusted(7, 7, -7, -7), self._color)
        left = int(circle.right()) + 6
        area = QRect(left, 6, int(rect.right()) - left - 1, 24)
        painter.setFont(self.bold_font(18))
        painter.setPen(QColor(theme.TEXT))
        paint_text(painter, area, str(self.value))
        painter.setFont(self.font())
        painter.setPen(QColor(theme.TEXT_MUTED))
        paint_text(painter, area.translated(0, 22).adjusted(0, 0, 0, -4), self.name)


class ResultDelegate(RowDelegate):
    actions = (("view", "eye", "Xem và sửa phiếu"), ("delete", "trash-2", "Xóa kết quả"))
    row_height = 48

    def __init__(self, page: "ScanPage"):
        super().__init__()
        self._page = page

    def paint_cell(self, painter: QPainter, option, index, result: Result) -> None:
        area = option.rect.adjusted(12, 0, -8, 0)
        if index.column() == GRADE:
            if index.data():
                grade = self._page.exam.thresholds.grade(result.score)
                icon, color, background = GRADE_STYLES[grade]
                paint_pill(painter, area, index.data(), color, background, icon)
            return
        if index.column() == STATUS:
            icon, color = STATUS_STYLES[result.status]
            box = QRectF(area.left(), area.center().y() - 8, 17, 17)
            icons.paint_icon(painter, icon, box, color)
            painter.setPen(QColor(color))
            area.adjust(24, 0, 0, 0)
        elif index.column() == SCORE:
            font = QFont(option.font)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
        paint_text(painter, area, index.data())


class ScanPage(QWidget):
    back = Signal()
    open_exams = Signal()
    open_stats = Signal(int)

    def __init__(self, exams, results):
        super().__init__()
        self.exams = exams
        self.repo = results
        self.exam_id: int | None = None
        self._exams: list[Exam] = []
        self._all: list[Result] = []
        self._filter: str | None = None
        self._sort = ("number", False)
        self._job: ScanJob | None = None
        self._updating = False
        self._leaving = False
        self.setAcceptDrops(True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 0, 4, 0)
        outer.setSpacing(0)
        self.import_button = button("Chọn ảnh phiếu", "images", "primary", self.pick)
        header = PageHeader(
            "Chấm phiếu", "Chọn hoặc kéo thả ảnh JPG, PNG vào đây để chấm", self.import_button
        )
        header.back.connect(self.back)
        outer.addWidget(header)

        tiles = QHBoxLayout()
        tiles.setContentsMargins(24, 10, 24, 0)
        tiles.setSpacing(8)
        self.tiles: dict[str, StatTile] = {}
        for key, name in RESULT_STATUSES.items():
            icon, color = STATUS_STYLES[key]
            background = {REVIEW: theme.WARNING_SOFT, DONE: theme.MOSS_SOFT}
            self.tiles[key] = StatTile(name, icon, color, background.get(key, theme.BACKGROUND))
        for key, name in GRADES.items():
            self.tiles[key] = StatTile(name, *GRADE_STYLES[key])
        for key, tile in self.tiles.items():
            tile.clicked.connect(lambda _=False, k=key: self._toggle_filter(k))
            tiles.addWidget(tile)
        self.tile_box = QWidget()
        self.tile_box.setLayout(tiles)
        outer.addWidget(self.tile_box)

        panel = Panel(padding=0)
        panel.body.setSpacing(0)
        panel.body.setContentsMargins(*[SHADOW_MARGIN + 1] * 4)
        outer.addWidget(panel, 1)
        self.filters = QWidget()
        filters = QHBoxLayout(self.filters)
        filters.setContentsMargins(16, 14, 16, 10)
        filters.setSpacing(10)
        self.exam_box = QComboBox()
        self.exam_box.setAccessibleName("Đợt kiểm tra")
        self.exam_box.setToolTip("Đợt kiểm tra đang xem")
        self.exam_box.setMaxVisibleItems(12)
        self.exam_box.currentIndexChanged.connect(self._exam_changed)
        filters.addWidget(self.exam_box, 3)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Tìm họ tên, đơn vị, mã đề…")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(
            icons.icon("search", theme.TEXT_MUTED), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search.textChanged.connect(self._apply)
        filters.addWidget(self.search, 2)
        panel.body.addWidget(self.filters)

        self.model = RowModel(COLUMNS, self._cells)
        self.table = RowTable(self.model, ResultDelegate(self), NAME)
        self.table.delegate.triggered.connect(self._act)
        self.table.opened.connect(self.view)
        self.table.sorted.connect(self._sort_by)
        self.table.show_sort(-1, False)
        self.exams_button = button("Mở danh sách đợt", "clipboard-list", "primary")
        self.exams_button.clicked.connect(self.open_exams)
        self.empty = EmptyState("scan", self.exams_button)
        self.content = QStackedWidget()
        self.content.addWidget(self.table)
        self.content.addWidget(self.empty)
        panel.body.addWidget(self.content, 1)

        foot_widget = QWidget()
        foot_widget.setFixedHeight(58)
        foot = QHBoxLayout(foot_widget)
        foot.setContentsMargins(20, 8, 16, 8)
        foot.setSpacing(12)
        self.status = label("", "muted")
        foot.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.hide()
        foot.addWidget(self.progress, 1)
        foot.addStretch()
        self.stop_button = button("Dừng", "x", on_click=self._stop)
        self.stop_button.hide()
        foot.addWidget(self.stop_button)
        self.review_button = button("Duyệt", "user-check", "primary", self.review)
        foot.addWidget(self.review_button)
        self.close_button = button("Kết thúc chấm", "check", on_click=self.close_exam)
        self.close_button.setToolTip("Người chưa nộp phiếu được tính là vắng")
        foot.addWidget(self.close_button)
        panel.body.addWidget(foot_widget)
        QShortcut(QKeySequence.StandardKey.Find, self, self.search.setFocus)
        for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            QShortcut(
                QKeySequence(key),
                self.table,
                self._view_current,
                context=Qt.ShortcutContext.WidgetShortcut,
            )

    # --- Dữ liệu ---

    @property
    def exam(self) -> Exam | None:
        return next((e for e in self._exams if e.id == self.exam_id), None)

    def reset(self, exam_id: int | None = None) -> None:
        """Về mặc định: đợt chưa chấm mới nhất hoặc đợt được chỉ định, không lọc."""
        self.exam_id = exam_id
        self._filter = None
        self._sort = ("number", False)
        self.table.show_sort(-1, False)
        self.search.clear()
        self.table.restore()

    def may_leave(self) -> bool:
        """Đang đọc ảnh thì hỏi. Chọn dừng thì vẫn xử lý xong các phiếu đã đọc rồi mới rời trang."""
        if self._job:
            text = "Còn ảnh chưa đọc. Các phiếu đã đọc vẫn được giữ lại."
            if not dialogs.confirm(
                self, "leave", "Dừng đọc ảnh phiếu?", text, "Dừng và rời trang", "Đọc tiếp"
            ):
                return False
            if self._job:  # có thể đã đọc xong trong lúc hỏi
                self._stop()
            self._leaving = True
            while self._job:
                QApplication.processEvents(QEventLoop.ProcessEventsFlag.WaitForMoreEvents)
            self._leaving = False
        return True

    def on_show(self) -> None:
        self.reload()
        self.table.setFocus()

    def reload(self, focus_id: int | None = None) -> None:
        every = self.exams.exams()
        self._any_exam = bool(every)
        # Chỉ hiện đợt chưa chấm xong, trừ khi cán bộ mở đúng một đợt từ danh sách đợt.
        self._exams = [e for e in every if not e.finished or e.id == self.exam_id]
        if self.exam is None:
            self.exam_id = self._exams[0].id if self._exams else None
        self._updating = True
        self.exam_box.clear()
        for exam in self._exams:
            self.exam_box.addItem(f"{exam.name}, {exam.exam_date:%d/%m/%Y}", exam.id)
        self.exam_box.setCurrentIndex(self.exam_box.findData(self.exam_id))
        self._updating = False
        self._all = self.repo.results(self.exam_id) if self.exam else []
        self._apply()
        if focus_id is not None:
            self.table.reveal(focus_id)

    def _exam_changed(self) -> None:
        if not self._updating:
            self.exam_id = self.exam_box.currentData()
            self._filter = None
            self.reload()

    def _cells(self, row: int, r: Result) -> tuple[str, ...]:
        marks = ("", "", "")
        if r.status != ABSENT:
            marks = (
                f"{r.correct}/{r.question_count}",
                format_score(r.score),
                GRADES[self.exam.thresholds.grade(r.score)],
            )
        status = RESULT_STATUSES[r.status]
        if r.status == REVIEW:
            status = f"Chờ duyệt, ngờ {len(r.doubts)} câu" if r.doubts else status
        return (str(row + 1), r.full_name, r.unit, r.code, *marks, status, "")

    def _matches(self, result: Result) -> bool:
        if self._filter in GRADES:
            grade = self.exam.thresholds.grade(result.score)
            return result.status == DONE and grade == self._filter
        return self._filter is None or result.status == self._filter

    def _apply(self) -> None:
        keyword = self.search.text()
        rows = [
            r
            for r in self._all
            if self._matches(r) and contains_words(f"{r.full_name} {r.unit} {r.code}", keyword)
        ]
        field, descending = self._sort
        self.model.set_rows(sorted(rows, key=SORT_KEYS[field], reverse=descending))
        counts = Counter(r.status for r in self._all)
        if self.exam:
            counts.update(grade_counts(self._all, self.exam.thresholds))
        for key, tile in self.tiles.items():
            tile.set_value(counts[key])
            tile.setChecked(key == self._filter)
        has_exam = self.exam is not None
        self.tile_box.setVisible(has_exam)
        self.filters.setVisible(has_exam)
        self.import_button.setEnabled(has_exam and not self._job)
        self.exams_button.setVisible(not has_exam)
        if has_exam:
            self.empty.set_text("Không có ai phù hợp", "Thử từ khóa khác hoặc bỏ bộ lọc.")
        elif self._any_exam:
            self.empty.set_text(
                "Các đợt đều đã chấm xong", "Muốn xem hoặc sửa phiếu cũ, mở từ danh sách đợt."
            )
        else:
            self.empty.set_text("Chưa có đợt kiểm tra", "Tạo đợt và in phiếu trước khi chấm.")
        self.content.setCurrentWidget(self.table if rows else self.empty)
        self.review_button.setVisible(counts[REVIEW] > 0 and not self._job)
        self.review_button.setText(f"Duyệt {counts[REVIEW]} phiếu")
        self.close_button.setVisible(
            has_exam
            and not self._job
            and not self.exam.finished
            and not counts[REVIEW]
            and counts[DONE] > 0
        )
        if not self._job:
            done = counts[DONE]
            passed = done - counts["failed"]
            text = f"Đã chấm {done} trên {len(self._all)} người"
            if done:
                text += f", tỷ lệ đạt {format_percent(Fraction(passed, done))}"
            self.status.setText(text if has_exam else "")

    def _toggle_filter(self, key: str) -> None:
        self._filter = None if key == self._filter else key
        self._apply()

    def _sort_by(self, column: int) -> None:
        field = COLUMNS[column][1]
        if field:
            current, descending = self._sort
            if field != current:
                self._sort = (field, False)
            else:
                self._sort = ("number", False) if descending else (field, True)
            self._apply()
        field, descending = self._sort
        index = next((i for i, c in enumerate(COLUMNS) if c[1] == field), -1)
        self.table.show_sort(index, descending)

    # --- Xem, sửa, xóa ---

    def _act(self, name: str, row: int) -> None:
        {"view": self.view, "delete": self.delete}[name](row)

    def _view_current(self) -> None:
        index = self.table.currentIndex()
        if index.isValid():
            self.view(index.row())

    def view(self, row: int) -> None:
        self._open(self.model.rows, row)

    def review(self) -> None:
        """Mở cửa sổ duyệt lần lượt từng chiến sĩ đang chờ duyệt."""
        rows = [r for r in self._all if r.status == REVIEW]
        if rows:
            self._open(rows, 0, approving=True)

    def _open(self, results: list[Result], index: int, approving: bool = False) -> None:
        was_finished = self.exam.finished
        dialog = ResultDialog(self, self.repo, self.exam, results, index, approving)
        dialog.exec()
        if not dialog.changed:
            return
        self.reload(dialog.current.id)
        if self.exam.finished and not was_finished:
            self._announce_finished()
        elif approving:
            dialogs.toast(self, f"Đã duyệt {len(dialog.approved)} phiếu")

    def close_exam(self) -> None:
        absent = [r.full_name for r in self._all if r.status == ABSENT]
        names = ", ".join(absent[:3])
        if len(absent) > 3:
            names += f" và {len(absent) - 3} người khác"
        text = (
            f"Còn {len(absent)} người chưa nộp phiếu: {names}. Những người này được tính là vắng. "
            "Vẫn chấm bổ sung được từ danh sách đợt."
        )
        if dialogs.confirm(self, "question", "Kết thúc chấm đợt này?", text, "Kết thúc chấm"):
            self.exams.close(self.exam_id)
            self.reload()
            self._announce_finished()

    def _announce_finished(self) -> None:
        total = summarize(self._all, self.exam.thresholds)
        text = (
            f"{self.exam.name}\n{total.done} người đã chấm, điểm trung bình "
            f"{format_score(total.average)}, tỷ lệ đạt {format_percent(total.pass_rate)}."
        )
        if dialogs.confirm(
            self, "success", "Đã chấm xong cả đợt", text, "Xem thống kê", "Ở lại trang này"
        ):
            self.open_stats.emit(self.exam_id)

    def delete(self, row: int) -> None:
        result = self.model.rows[row]
        if result.status == ABSENT:
            dialogs.toast(self, "Người này chưa có kết quả", "info")
            return
        text = f"{result.full_name}, {format_score(result.score)} điểm. Có thể nhập lại ảnh phiếu."
        if dialogs.confirm(self, "delete", "Xóa kết quả này?", text, "Xóa"):
            self.repo.delete([result.id])
            self.reload()
            dialogs.toast(self, "Đã xóa kết quả", "delete")

    # --- Nhập ảnh ---

    def dragEnterEvent(self, event) -> None:
        if self.exam and not self._job and event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        paths = []
        for url in event.mimeData().urls():
            path = Path(url.toLocalFile())
            found = sorted(path.iterdir()) if path.is_dir() else [path]
            paths += [p for p in found if p.suffix.lower() in SUFFIXES]
        event.acceptProposedAction()
        self.start(paths)

    def pick(self) -> None:
        pictures = open_folder(QStandardPaths.StandardLocation.PicturesLocation, PHOTOS)
        pattern = " ".join(f"*{suffix}" for suffix in SUFFIXES)
        names, _ = QFileDialog.getOpenFileNames(
            self, "Chọn ảnh phiếu trả lời", pictures, f"Ảnh hoặc PDF ({pattern})"
        )
        self.start([Path(name) for name in names])

    def start(self, paths: list[Path]) -> None:
        if not paths or self._job:
            return
        self._saved: Counter[int] = Counter()  # số phiếu ghi được theo từng đợt
        self._same = 0
        self._failed: list[str] = []
        self._pending: list[tuple[SheetPhoto, tuple[int, Result] | None]] = []
        self._job = ScanJob(self, paths)
        self._job.photo.connect(self._take)
        self._job.file_done.connect(self._advance)
        self._job.finished.connect(self._finish)
        self.progress.setRange(0, len(paths))
        self._advance(0)
        self._set_busy(True)
        self._job.start()

    def _advance(self, done: int) -> None:
        self.progress.setValue(done)
        self.status.setText(f"Đã đọc {done}/{self.progress.maximum()} tệp")

    def _set_busy(self, busy: bool) -> None:
        self.progress.setVisible(busy)
        self.stop_button.setVisible(busy)
        self.stop_button.setEnabled(True)
        self.exam_box.setEnabled(not busy)
        self._apply()

    def _stop(self) -> None:
        self._job.requestInterruption()
        self.stop_button.setEnabled(False)

    @property
    def busy(self) -> bool:
        """Đang đọc ảnh ở luồng nền."""
        return self._job is not None

    def wait_for_job(self) -> None:
        """Dừng luồng đọc ảnh trước khi đóng phần mềm."""
        if self._job:
            self._job.requestInterruption()
            self._job.wait()

    def _take(self, photo: SheetPhoto) -> None:
        """Ghi ngay để không mất bài, chờ cán bộ duyệt. Phiếu trùng hoặc không có QR hỏi sau."""
        if photo.error:
            self._failed.append(f"{photo.name}: {photo.error}")
            return
        if not photo.scan.code:
            self._pending.append((photo, None))
            return
        found = self.repo.find(photo.scan.code)
        if not found:
            self._failed.append(f"{photo.name}: Phiếu không thuộc đợt nào trong phần mềm.")
            return
        self._accept(photo, *found)

    def _accept(self, photo: SheetPhoto, exam_id: int, result: Result) -> None:
        if sl.layout_for(result.question_count) != photo.scan.layout:
            self._failed.append(f"{photo.name}: Cỡ phiếu không khớp với đợt kiểm tra.")
            return
        marks = read_marks(photo.scan.fill[: result.question_count])
        if result.status != ABSENT:
            if result.answers == marks.answers:
                self._keep(exam_id, result)
            else:
                self._pending.append((photo, (exam_id, result)))
            return
        self._save(photo, exam_id, result.id, marks)

    def _save(self, photo: SheetPhoto, exam_id: int, paper_id: int, marks: Marks) -> None:
        self.repo.save(paper_id, marks.answers, marks.doubts, False, photo.jpeg)
        self._saved[exam_id] += 1

    def _keep(self, exam_id: int, result: Result) -> None:
        """Ảnh trùng phiếu đã có. Phiếu đó chưa duyệt thì vẫn đưa vào lượt duyệt này."""
        if result.status == REVIEW:
            self._saved[exam_id] += 1
        else:
            self._same += 1

    def _finish(self) -> None:
        self._job = None
        self._set_busy(False)
        while self._pending:
            photo, owner = self._pending.pop(0)
            if owner:
                self._ask_replace(photo, *owner)
            else:
                self._ask_owner(photo)
        if self._saved and self.exam_id not in self._saved:
            self.exam_id = self._saved.most_common(1)[0][0]
            self._filter = None
        self.reload()
        self._summary()
        for exam_id, _ in self._saved.most_common():
            if self._leaving or not self.isVisible():
                break  # các phiếu đã ghi nằm ở trạng thái chờ duyệt
            if exam_id != self.exam_id:
                self.exam_id = exam_id
                self.reload()
            self.review()

    def _ask_owner(self, photo: SheetPhoto) -> None:
        results = self.repo.results(self.exam_id)
        dialog = AssignDialog(self, photo.name, photo.scan.image, self.exam, results)
        if dialog.exec():
            self._accept(photo, self.exam_id, dialog.chosen)
        else:
            self._failed.append(f"{photo.name}: Đã bỏ qua vì không đọc được mã QR.")

    def _ask_replace(self, photo: SheetPhoto, exam_id: int, result: Result) -> None:
        result = self.repo.result(result.id)
        marks = read_marks(photo.scan.fill[: result.question_count])
        if result.answers == marks.answers:
            self._keep(exam_id, result)
            return
        text = (
            f"{result.full_name} đã có kết quả {result.correct}/{result.question_count} câu đúng. "
            f"Ảnh {photo.name} đọc ra bài làm khác. Thay bằng ảnh mới?"
        )
        if dialogs.confirm(
            self, "warning", "Phiếu đã có kết quả", text, "Thay ảnh mới", "Giữ kết quả cũ"
        ):
            self._save(photo, exam_id, result.id, marks)
        else:
            self._keep(exam_id, result)

    def _summary(self) -> None:
        """Báo những ảnh không dùng được. Ảnh đọc tốt thì vào thẳng cửa sổ duyệt."""
        if not self._failed and not self._same:
            return
        parts = []
        if self._saved:
            parts.append(f"Đã đọc {sum(self._saved.values())} phiếu, mời duyệt từng người.")
        if self._same:
            parts.append(f"{self._same} ảnh trùng phiếu đã duyệt, giữ kết quả cũ.")
        if self._failed:
            shown = self._failed[:5]
            parts.append(f"{len(self._failed)} ảnh chưa dùng được:")
            parts += shown
            if len(self._failed) > len(shown):
                parts.append(f"và {len(self._failed) - len(shown)} ảnh khác.")
        dialogs.inform(self, "warning", "Đã đọc xong ảnh", "\n".join(parts))
