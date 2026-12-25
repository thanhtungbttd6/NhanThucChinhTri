"""Biểu đồ tự vẽ bằng QPainter. Rê chuột vào từng phần để xem số liệu đầy đủ."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from app.core.grading import GRADES, format_score
from app.core.statistics import Summary, format_percent
from app.ui import theme
from app.ui.table import paint_text

GAP = 2  # khoảng trống giữa hai phần liền nhau
RIGHT = Qt.AlignmentFlag.AlignRight
CENTER = Qt.AlignmentFlag.AlignHCenter


def grade_parts(grades: Mapping[str, int]) -> list[tuple[str, int, Fraction]]:
    """(mức, số người, tỷ lệ) của các mức có người."""
    total = sum(grades.values())
    return [(grade, count, Fraction(count, total)) for grade, count in grades.items() if count]


class Chart(QWidget):
    """Khung chung: vùng rê chuột kèm lời giải thích và vùng bấm được."""

    clicked = Signal(int)

    def __init__(self, name: str):
        super().__init__()
        self.setAccessibleName(name)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._hits: list[tuple[QRectF, str, int | None]] = []
        self._shown = ""

    def bold(self, size: int = 14) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(size)
        font.setWeight(QFont.Weight.DemiBold)
        return font

    def draw(self, painter: QPainter) -> None:
        raise NotImplementedError

    def paintEvent(self, event) -> None:
        self._hits.clear()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(self.font())
        self.draw(painter)

    def _hit(self, position) -> tuple[str, int | None]:
        return next((hit[1:] for hit in self._hits if hit[0].contains(position)), ("", None))

    def mouseMoveEvent(self, event) -> None:
        text, key = self._hit(event.position())
        shape = Qt.CursorShape.ArrowCursor if key is None else Qt.CursorShape.PointingHandCursor
        self.setCursor(shape)
        if text != self._shown:
            self._shown = text
            QToolTip.showText(event.globalPosition().toPoint(), text, self)

    def leaveEvent(self, event) -> None:
        self._shown = ""
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        key = self._hit(event.position())[1]
        if key is not None and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(key)

    def fill(self, painter: QPainter, rect: QRectF, color: str, radius: float = 4) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(rect, radius, radius)

    def paint_grades(
        self, painter: QPainter, area: QRectF, grades: Mapping[str, int], prefix="", inside=False
    ) -> None:
        """Thanh chia phần theo mức xếp loại. `inside` in tỷ lệ vào phần đủ rộng."""
        parts = grade_parts(grades)
        room = area.width() - GAP * (len(parts) - 1)
        left = area.left()
        for grade, count, share in parts:
            block = QRectF(left, area.top(), room * float(share), area.height())
            left = block.right() + GAP
            self.fill(painter, block, theme.CHART_GRADES[grade], min(4, block.width() / 2))
            text = format_percent(share)
            self._hits.append(
                (
                    block.adjusted(0, -6, 0, 6),
                    f"{prefix}{GRADES[grade]}: {count} người, {text}",
                    None,
                )
            )
            painter.setFont(self.bold())
            if inside and painter.fontMetrics().horizontalAdvance(text) + 20 <= block.width():
                light = grade in ("excellent", "failed")
                painter.setPen(QColor(theme.SURFACE if light else theme.TEXT))
                paint_text(painter, block.toRect().adjusted(10, 0, 0, 0), text)
            painter.setFont(self.font())


class GradeBar(Chart):
    """Tỷ lệ bốn mức xếp loại của cả đợt."""

    def __init__(self):
        super().__init__("Tỷ lệ xếp loại")
        self.setFixedHeight(28)
        self.grades: Mapping[str, int] = {}

    def set_grades(self, grades: Mapping[str, int]) -> None:
        self.grades = grades
        self.setAccessibleDescription(
            ", ".join(f"{GRADES[grade]} {count} người" for grade, count in grades.items())
        )
        self.update()

    def draw(self, painter: QPainter) -> None:
        if sum(self.grades.values()):
            self.paint_grades(painter, QRectF(self.rect()), self.grades, inside=True)
        else:
            self.fill(painter, QRectF(self.rect()), theme.BACKGROUND)


class GradeLegend(Chart):
    """Chú thích màu kèm số người từng mức."""

    def __init__(self):
        super().__init__("Số người từng mức xếp loại")
        self.setFixedHeight(48)
        self.grades: Mapping[str, int] = dict.fromkeys(GRADES, 0)

    def set_grades(self, grades: Mapping[str, int]) -> None:
        self.grades = grades
        self.update()

    def draw(self, painter: QPainter) -> None:
        width = self.width() // len(GRADES)
        for index, (grade, name) in enumerate(GRADES.items()):
            left = index * width
            self.fill(painter, QRectF(left, 7, 10, 10), theme.CHART_GRADES[grade], 3)
            painter.setPen(QColor(theme.TEXT_MUTED))
            painter.setFont(self.font())
            paint_text(painter, QRect(left + 16, 0, width - 18, 24), name)
            painter.setPen(QColor(theme.TEXT))
            painter.setFont(self.bold(15))
            paint_text(painter, QRect(left + 16, 23, width - 18, 24), f"{self.grades[grade]} người")


class UnitChart(Chart):
    """Mỗi đơn vị một thanh xếp loại, tỷ lệ đạt ghi ở cuối dòng."""

    ROW = 44

    def __init__(self):
        super().__init__("Kết quả theo đơn vị")
        self.units: list[tuple[str, Summary]] = []

    def set_units(self, units: list[tuple[str, Summary]]) -> None:
        self.units = units
        self.setFixedHeight(max(1, len(units)) * self.ROW)
        self.setAccessibleDescription(
            ", ".join(f"{name}: tỷ lệ đạt {format_percent(s.pass_rate)}" for name, s in units)
        )
        self.update()

    def draw(self, painter: QPainter) -> None:
        name_width = min(170, self.width() // 3)
        value_width = 64
        for index, (name, summary) in enumerate(self.units):
            top = index * self.ROW
            painter.setPen(QColor(theme.TEXT))
            paint_text(painter, QRect(0, top, name_width - 10, self.ROW), name)
            bar = QRectF(name_width, top + self.ROW / 2 - 9, 0, 18)
            bar.setRight(self.width() - value_width)
            if summary.done:
                self.paint_grades(painter, bar, summary.grades, f"{name}\n")
            else:
                self.fill(painter, bar, theme.BACKGROUND)
                painter.setPen(QColor(theme.TEXT_MUTED))
                paint_text(painter, bar.toRect().adjusted(10, 0, 0, 0), "Chưa có phiếu đã chấm")
            painter.setPen(QColor(theme.TEXT))
            painter.setFont(self.bold())
            area = QRect(self.width() - value_width, top, value_width, self.ROW)
            paint_text(painter, area, format_percent(summary.pass_rate), RIGHT)
            painter.setFont(self.font())
            text = (
                f"{name}\nĐạt {summary.passed} trên {summary.done} người đã chấm\n"
                f"Dự kiểm tra {summary.participants}, chưa nộp {summary.absent}"
            )
            self._hits.append((QRectF(0, top, self.width(), self.ROW), text, None))


@dataclass(frozen=True)
class RateRow:
    name: str
    correct: int
    total: int

    @property
    def rate(self) -> Fraction | None:
        return Fraction(self.correct, self.total) if self.total else None


class RateChart(Chart):
    """Thanh ngang tỷ lệ trả lời đúng, mỗi dòng một chủ đề hoặc mức độ."""

    ROW = 36

    def __init__(self, name: str):
        super().__init__(name)
        self.rows: list[RateRow] = []

    def set_rows(self, rows: Sequence[RateRow]) -> None:
        self.rows = list(rows)
        self.setFixedHeight(max(1, len(self.rows)) * self.ROW)
        self.setAccessibleDescription(
            ", ".join(f"{row.name}: đúng {format_percent(row.rate)}" for row in self.rows)
        )
        self.update()

    def draw(self, painter: QPainter) -> None:
        widest = max(
            (painter.fontMetrics().horizontalAdvance(r.name) for r in self.rows), default=0
        )
        name_width = min(widest + 16, self.width() * 11 // 20)
        value_width = 60
        room = self.width() - name_width - value_width
        for index, row in enumerate(self.rows):
            top = index * self.ROW
            painter.setPen(QColor(theme.TEXT))
            paint_text(painter, QRect(0, top, name_width - 12, self.ROW), row.name)
            line = QRectF(name_width, top + 4, 1, self.ROW - 8)
            painter.fillRect(line, QColor(theme.BORDER_STRONG))
            if row.correct:
                width = max(4.0, room * float(row.rate))
                bar = QRectF(name_width, top + self.ROW / 2 - 8, width, 16)
                self.fill(painter, bar, theme.ACCENT)
                painter.fillRect(QRectF(bar.left(), bar.top(), 4, 16), QColor(theme.ACCENT))
            painter.setPen(QColor(theme.TEXT))
            painter.setFont(self.bold())
            area = QRect(self.width() - value_width, top, value_width, self.ROW)
            paint_text(painter, area, format_percent(row.rate), RIGHT)
            painter.setFont(self.font())
            text = f"{row.name}\nĐúng {row.correct} trên {row.total} lượt trả lời"
            self._hits.append((QRectF(0, top, self.width(), self.ROW), text, None))


@dataclass(frozen=True)
class TrendPoint:
    key: int
    label: str  # nhãn ngắn ở trục ngang
    title: str
    summary: Summary


class TrendChart(Chart):
    """Tỷ lệ đạt của các đợt gần nhất. Bấm vào cột để xem đợt đó."""

    def __init__(self):
        super().__init__("Tỷ lệ đạt qua các đợt")
        self.setMinimumHeight(170)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.points: list[TrendPoint] = []
        self.current: int | None = None

    def set_points(self, points: list[TrendPoint], current: int | None) -> None:
        self.points, self.current = points, current
        self.setAccessibleDescription(
            ", ".join(f"{p.title}: {format_percent(p.summary.pass_rate)}" for p in points)
        )
        self.update()

    def draw(self, painter: QPainter) -> None:
        plot = QRectF(46, 24, self.width() - 46, self.height() - 52)
        for share in (0, 50, 100):
            y = round(plot.bottom() - plot.height() * share / 100) + 0.5
            painter.setPen(QPen(QColor(theme.BORDER_STRONG if share == 0 else theme.BORDER), 1))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(QColor(theme.TEXT_MUTED))
            paint_text(painter, QRect(0, int(y) - 11, 40, 22), f"{share}%", RIGHT)
        if not self.points:
            return
        band = min(110.0, plot.width() / len(self.points))
        for index, point in enumerate(self.points):
            left = plot.left() + index * band
            middle = left + band / 2
            chosen = point.key == self.current
            rate = point.summary.pass_rate
            height = plot.height() * float(rate or 0)
            if height:
                bar = QRectF(middle - 12, plot.bottom() - height, 24, height)
                color = theme.ACCENT if chosen else theme.CHART_SOFT
                self.fill(painter, bar, color, min(4, height / 2))
                foot = min(4.0, height)
                painter.fillRect(QRectF(bar.left(), bar.bottom() - foot, 24, foot), QColor(color))
            painter.setFont(self.bold() if chosen else self.font())
            painter.setPen(QColor(theme.TEXT if chosen else theme.TEXT_MUTED))
            value = QRect(int(left), int(plot.bottom() - height) - 23, int(band), 20)
            text = format_percent(rate)
            size = painter.fontMetrics().horizontalAdvance(text) + 8
            # Che đường kẻ ngang phía sau con số.
            plate = QRectF(middle - size / 2, value.top(), size, value.height())
            painter.fillRect(plate, QColor(theme.SURFACE))
            paint_text(painter, value, text, CENTER)
            below = QRect(int(left), int(plot.bottom()) + 5, int(band), 22)
            paint_text(painter, below, point.label, CENTER)
            painter.setFont(self.font())
            text = (
                f"{point.title}\nĐạt {point.summary.passed} trên {point.summary.done} người đã chấm"
            )
            self._hits.append((QRectF(left, 0, band, self.height()), text, point.key))


class ScoreLine(Chart):
    """Điểm của một người qua các đợt, trục từ 0 đến 10."""

    def __init__(self, points: list[tuple[str, str, Fraction]]):
        """Mỗi điểm gồm nhãn trục ngang, lời giải thích và điểm số."""
        super().__init__("Điểm qua các đợt")
        self.points = points
        self.setFixedHeight(180)
        self.setAccessibleDescription(
            ", ".join(f"{label}: {format_score(score)}" for label, _, score in points)
        )

    def draw(self, painter: QPainter) -> None:
        plot = QRectF(34, 24, self.width() - 34, self.height() - 52)
        for value in (0, 5, 10):
            y = round(plot.bottom() - plot.height() * value / 10) + 0.5
            painter.setPen(QPen(QColor(theme.BORDER_STRONG if value == 0 else theme.BORDER), 1))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(QColor(theme.TEXT_MUTED))
            paint_text(painter, QRect(0, int(y) - 11, 26, 22), str(value), RIGHT)
        if not self.points:
            return
        band = min(160.0, plot.width() / len(self.points))
        spots = [
            QPointF(
                plot.left() + (index + 0.5) * band,
                plot.bottom() - plot.height() * float(score) / 10,
            )
            for index, (_, _, score) in enumerate(self.points)
        ]
        path = QPainterPath(spots[0])
        for spot in spots[1:]:
            path.lineTo(spot)
        pen = QPen(QColor(theme.ACCENT), 2)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        labels = len(self.points) <= 8  # nhiều đợt thì chỉ ghi điểm đợt cuối
        for index, (spot, (name, text, score)) in enumerate(zip(spots, self.points, strict=True)):
            painter.setPen(QPen(QColor(theme.SURFACE), 2))
            painter.setBrush(QColor(theme.ACCENT))
            painter.drawEllipse(spot, 6, 6)
            left = int(spot.x() - band / 2)
            if labels or index == len(spots) - 1:
                painter.setPen(QColor(theme.TEXT))
                painter.setFont(self.bold())
                above = QRect(left, int(spot.y()) - 29, int(band), 20)
                paint_text(painter, above, format_score(score), CENTER)
                painter.setFont(self.font())
                painter.setPen(QColor(theme.TEXT_MUTED))
                below = QRect(left, int(plot.bottom()) + 5, int(band), 22)
                paint_text(painter, below, name, CENTER)
            self._hits.append((QRectF(left, 0, band, self.height()), text, None))
