"""Màn hình chào khi mở phần mềm."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app import __version__
from app.ui import icons, theme
from app.ui.widgets import button, label


class WelcomePage(QWidget):
    start = Signal()

    def __init__(self):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(40, 24, 40, 20)
        outer.addStretch(1)
        row = QHBoxLayout()
        row.setSpacing(48)
        row.addStretch(1)

        texts = QVBoxLayout()
        texts.setSpacing(10)
        texts.addStretch()
        texts.addWidget(label("CÔNG TÁC ĐẢNG, CÔNG TÁC CHÍNH TRỊ", "group"))
        title = label("Kiểm tra nhận thức\nchính trị", "display")
        texts.addWidget(title)
        lead = label(
            "Soạn câu hỏi, in đề, chấm phiếu và theo dõi kết quả của từng chiến sĩ "
            "trong đại đội, trên một máy tính.",
            "lead",
            wrap=True,
        )
        lead.setFixedWidth(430)
        texts.addWidget(lead)
        texts.addSpacing(14)
        self.start_button = button("Bắt đầu", "arrow-right", "hero", self.start.emit)
        self.start_button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.start_button.setAutoDefault(True)
        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignAbsolute
        texts.addWidget(self.start_button, alignment=left)
        texts.addStretch()
        row.addLayout(texts)
        row.addWidget(icons.Illustration("welcome", QSize(480, 400)))
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)

        foot = QHBoxLayout()
        mark = QLabel()
        mark.setPixmap(icons.pixmap("wifi-off", theme.MOSS, 18))
        foot.addWidget(mark)
        foot.addWidget(label("Chạy hoàn toàn ngoại tuyến. Dữ liệu chỉ lưu trên máy này.", "muted"))
        foot.addStretch()
        foot.addWidget(label(f"Phiên bản {__version__}", "muted"))
        outer.addLayout(foot)

    def on_show(self) -> None:
        self.start_button.setFocus()
