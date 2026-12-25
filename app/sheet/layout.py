"""Bố cục phiếu trả lời, tính bằng mm. Phần in và phần đọc ảnh cùng dùng tệp này.

Gốc tọa độ là góc trên trái của mã góc số 1. Đường viền khung nằm ngoài 4 mã góc 3 mm.
"""

from dataclasses import dataclass

PAGE_WIDTH, PAGE_HEIGHT = 210.0, 297.0
FRAME_WIDTH = 180.0
FRAME_LEFT = (PAGE_WIDTH - FRAME_WIDTH) / 2
FRAME_TOP = 44.0
BORDER_GAP = 3.0

MARKER_SIZE = 12.0
QR_LEFT, QR_TOP, QR_SIZE = 137.0, 0.0, 23.0
INFO_LEFT, INFO_WIDTH = 16.0, 116.0
HEADER_BOTTOM = 32.0  # đường kẻ dưới phần tên, đơn vị, mã đề

COLUMNS = 3
COLUMN_WIDTH = FRAME_WIDTH / COLUMNS
FIRST_BUBBLE_X = 20.0
BUBBLE_STEP = 10.0
BUBBLE_RADIUS = 2.8
LETTERS_Y = 36.5
FIRST_ROW_Y = 42.0
ROW_STEP = 8.2
GROUP_SIZE, GROUP_GAP = 5, 2.0  # cách thêm sau mỗi 5 câu cho dễ dò

QR_PREFIX = "NT1-"


@dataclass(frozen=True)
class SheetLayout:
    """Một cỡ phiếu. Mỗi cỡ dùng bộ mã góc riêng nên ảnh tự cho biết cỡ phiếu."""

    rows: int  # số câu mỗi cột
    first_marker: int

    @property
    def capacity(self) -> int:
        return self.rows * COLUMNS

    @property
    def height(self) -> float:
        return self._row_y(self.rows - 1) + BUBBLE_RADIUS + 4 + MARKER_SIZE

    @property
    def markers(self) -> dict[int, tuple[float, float]]:
        """Góc trên trái của từng mã: trên trái, trên phải, dưới phải, dưới trái."""
        right, bottom = FRAME_WIDTH - MARKER_SIZE, self.height - MARKER_SIZE
        corners = ((0.0, 0.0), (right, 0.0), (right, bottom), (0.0, bottom))
        return {self.first_marker + i: corner for i, corner in enumerate(corners)}

    @staticmethod
    def _row_y(row: int) -> float:
        return FIRST_ROW_Y + row * ROW_STEP + row // GROUP_SIZE * GROUP_GAP

    def bubble(self, question: int, option: int) -> tuple[float, float]:
        """Tâm ô tô. `question` tính từ 0, `option` 0–3 ứng với A–D."""
        column, row = divmod(question, self.rows)
        x = column * COLUMN_WIDTH + FIRST_BUBBLE_X + option * BUBBLE_STEP
        return x, self._row_y(row)


LAYOUTS = (SheetLayout(10, 0), SheetLayout(15, 4), SheetLayout(20, 8))


def layout_for(question_count: int) -> SheetLayout:
    return next(layout for layout in LAYOUTS if layout.capacity >= question_count)
