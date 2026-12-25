"""Trang chủ: các thẻ chức năng nằm giữa màn hình."""

from datetime import date

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from app import APP_NAME
from app.ui import icons
from app.ui.widgets import FeatureCard, SoundButton, button, label

# khóa, tên, mô tả, hình, đã dùng được
FEATURES = (
    ("soldiers", "Danh sách chiến sĩ", "Hồ sơ, tìm kiếm, nhập từ Excel", True),
    ("questions", "Ngân hàng câu hỏi", "Soạn, phân loại, duyệt câu", True),
    ("pdf", "Câu hỏi từ tài liệu", "Gợi ý từ bài giảng PDF, Word", True),
    ("exam", "Đợt kiểm tra", "Tạo đề, in đề và phiếu trả lời", True),
    ("scan", "Chấm phiếu", "Chấm tự động từ ảnh phiếu tô", True),
    ("stats", "Thống kê", "Tỷ lệ giỏi, khá, đạt, không đạt", True),
    ("settings", "Cài đặt", "Mức điểm, đơn vị, sao lưu", True),
)
WEEKDAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật")


class HomePage(QWidget):
    open_feature = Signal(str)
    open_demo = Signal()

    def __init__(self, roster, questions, exams, demo: bool = False):
        super().__init__()
        self._roster = roster
        self._questions = questions
        self._exams = exams
        self._columns = 0
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        top = QHBoxLayout()
        top.setContentsMargins(28, 16, 28, 4)
        top.setSpacing(12)
        top.addWidget(icons.Illustration("logo", QSize(40, 40)))
        top.addWidget(label(APP_NAME, "label"))
        top.addStretch()
        self.today = label("", "muted")
        top.addWidget(self.today)
        if not demo:
            top.addWidget(button("Xem dữ liệu mẫu", "eye", on_click=self.open_demo.emit))
        self.sound_button = SoundButton()
        top.addWidget(self.sound_button)
        outer.addLayout(top)

        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(16, 0, 16, 12)
        column.setSpacing(0)
        column.addStretch(1)
        heading = label("Hôm nay bạn cần làm gì?", "title")
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(heading)
        lead = label("Chọn một chức năng để bắt đầu", "lead")
        lead.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(lead)
        column.addSpacing(6)
        self._grid = QWidget()
        self._rows = QVBoxLayout(self._grid)
        self._rows.setContentsMargins(0, 0, 0, 0)
        self._rows.setSpacing(0)
        column.addWidget(self._grid)
        column.addStretch(2)
        area.setWidget(content)
        outer.addWidget(area, 1)

        self.cards: dict[str, FeatureCard] = {}
        for key, title, description, ready in FEATURES:
            card = FeatureCard(title, description, key, "" if ready else "Sắp có", ready)
            card.clicked.connect(lambda _=False, k=key: self.open_feature.emit(k))
            self.cards[key] = card
        self._arrange(4)

    def _arrange(self, columns: int) -> None:
        """Xếp thẻ thành hàng, hàng cuối canh giữa."""
        if columns == self._columns:
            return
        self._columns = columns
        while self._rows.count():
            row = self._rows.takeAt(0).layout()
            while row.count():
                row.takeAt(0)
            row.deleteLater()
        cards = list(self.cards.values())
        for start in range(0, len(cards), columns):
            row = QHBoxLayout()
            row.setSpacing(0)
            row.addStretch()
            for card in cards[start : start + columns]:
                row.addWidget(card)
            row.addStretch()
            self._rows.addLayout(row)
        # Chiều cao cố định để lề trên và lề dưới chia đúng phần còn trống.
        self._grid.setFixedHeight(self._rows.count() * FeatureCard.HEIGHT)

    def resizeEvent(self, event) -> None:
        self._arrange(max(1, min(4, (self.width() - 44) // FeatureCard.WIDTH)))
        super().resizeEvent(event)

    def on_show(self) -> None:
        now = date.today()
        self.today.setText(f"{WEEKDAYS[now.weekday()]}, {now:%d/%m/%Y}")
        self.sound_button.refresh()
        for key, repository, unit in (
            ("soldiers", self._roster, "người"),
            ("questions", self._questions, "câu"),
            ("exam", self._exams, "đợt"),
        ):
            count = repository.count()
            self.cards[key].set_badge(f"{count} {unit}" if count else "")
