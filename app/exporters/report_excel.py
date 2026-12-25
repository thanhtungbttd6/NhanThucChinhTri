"""Báo cáo một đợt kiểm tra ra Excel: tổng hợp, kết quả từng người, tỷ lệ đúng từng câu."""

from collections.abc import Sequence
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from app.core.exams import Exam
from app.core.grading import (
    BLANK,
    DONE,
    GRADES,
    MULTIPLE,
    RESULT_STATUSES,
    Result,
    format_score,
)
from app.core.questions import LEVELS
from app.core.statistics import QuestionStat, Summary, summarize, summarize_units

_FONT = "Times New Roman"
_EDGE = Border(*[Side(style="thin", color="8A867A")] * 4)
_HEAD = PatternFill("solid", fgColor="FBEDE5")
_PERCENT, _SCORE = "0.0%", "0.00"


def _put(sheet: Worksheet, row: int, column: int, value, bold=False, size=12, wrap=False):
    cell = sheet.cell(row, column)
    if isinstance(value, str):
        cell.value = value
        cell.data_type = "s"  # tên bắt đầu bằng "=" không bị hiểu thành công thức
    else:
        cell.value = float(value) if value is not None and not isinstance(value, int) else value
    cell.font = Font(name=_FONT, size=size, bold=bold)
    cell.alignment = Alignment(vertical="center", wrap_text=wrap)
    return cell


def _title(sheet: Worksheet, exam: Exam, title: str, columns: int) -> int:
    """Viết phần đầu trang và trả về hàng tiếp theo."""
    subtitle = f"{exam.name}, ngày {exam.exam_date:%d/%m/%Y}"
    lines = [(exam.unit.upper(), 12, True), (title.upper(), 14, True), (subtitle, 12, False)]
    row = 1
    for text, size, bold in lines:
        if not text:
            continue
        sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=columns)
        cell = _put(sheet, row, 1, text, bold, size)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        row += 1
    return row + 1


def _table(sheet: Worksheet, row: int, headers: Sequence[str], rows, formats=None, left=()) -> int:
    """Kẻ bảng, trả về hàng trống sau bảng. `left` là các cột canh trái và tự xuống dòng."""
    formats = formats or {}
    for column, text in enumerate(headers, start=1):
        cell = _put(sheet, row, column, text, bold=True)
        cell.fill, cell.border = _HEAD, _EDGE
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for values in rows:
        row += 1
        for column, value in enumerate(values, start=1):
            cell = _put(sheet, row, column, value)
            cell.border = _EDGE
            side = "left" if column in left else "center"
            cell.alignment = Alignment(horizontal=side, vertical="center", wrap_text=column in left)
            if column in formats:
                cell.number_format = formats[column]
    return row + 2


def _page_setup(sheet: Worksheet, widths: Sequence[int], landscape=False) -> None:
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.orientation = "landscape" if landscape else "portrait"
    sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = 1, 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True


def _summary_row(name: str, s: Summary) -> tuple:
    return (
        name,
        s.participants,
        s.done,
        *(s.grades[grade] for grade in GRADES),
        s.pass_rate,
        s.average,
    )


def _overview(sheet: Worksheet, exam: Exam, results: Sequence[Result]) -> None:
    total = summarize(results, exam.thresholds)
    row = _title(sheet, exam, "Tổng hợp kết quả kiểm tra", 9)
    marks = exam.thresholds
    notes = [
        f"Số câu hỏi: {exam.question_count}. Thời gian làm bài: {exam.minutes} phút.",
        f"Mức điểm: giỏi từ {format_score(marks.excellent)}, khá từ {format_score(marks.good)}, "
        f"đạt từ {format_score(marks.passed)}.",
        f"Chưa nộp phiếu: {total.absent} người. Phiếu chờ xem lại, chưa tính: {total.review}.",
    ]
    for text in notes:
        _put(sheet, row, 1, text)
        row += 1
    headers = ("Đơn vị", "Dự kiểm tra", "Đã chấm", *GRADES.values(), "Tỷ lệ đạt", "Điểm TB")
    rows = [_summary_row(name, s) for name, s in summarize_units(results, marks)]
    rows.append(_summary_row("Toàn đợt", total))
    end = _table(sheet, row + 1, headers, rows, {8: _PERCENT, 9: _SCORE}, left=(1,))
    for column in range(1, len(headers) + 1):
        sheet.cell(end - 2, column).font = Font(name=_FONT, size=12, bold=True)
    _put(sheet, end, 1, "Tỷ lệ đạt tính trên số người đã chấm, không tính người vắng.")
    _page_setup(sheet, (26, 12, 11, 10, 10, 10, 12, 12, 11), landscape=True)


def _people(sheet: Worksheet, exam: Exam, results: Sequence[Result]) -> None:
    row = _title(sheet, exam, "Kết quả từng người", 8)
    rows = []
    for index, r in enumerate(results, start=1):
        marks = (None, None, None)
        if r.status == DONE:
            marks = (r.correct, r.score, GRADES[exam.thresholds.grade(r.score)])
        note = "" if r.status == DONE else RESULT_STATUSES[r.status]
        rows.append((index, r.full_name, r.unit, r.code, *marks, note))
    headers = ("STT", "Họ và tên", "Đơn vị", "Mã đề", "Số câu đúng", "Điểm", "Xếp loại", "Ghi chú")
    _table(sheet, row, headers, rows, {6: _SCORE}, left=(2, 3))
    sheet.freeze_panes = sheet.cell(row + 1, 1)
    sheet.print_title_rows = f"{row}:{row}"
    _page_setup(sheet, (6, 28, 18, 9, 10, 9, 13, 15))


def _questions(sheet: Worksheet, exam: Exam, stats: Sequence[QuestionStat]) -> None:
    row = _title(sheet, exam, "Tỷ lệ trả lời đúng từng câu", 9)
    rows = []
    for index, stat in enumerate(stats, start=1):
        question = stat.question
        rows.append(
            (
                index,
                question.content,
                question.topic,
                LEVELS[question.level],
                f"{question.answer}. {question.options['ABCD'.index(question.answer)]}",
                stat.correct,
                stat.total - stat.correct - stat.choices[BLANK] - stat.choices[MULTIPLE],
                stat.choices[BLANK] + stat.choices[MULTIPLE],
                stat.rate,
            )
        )
    headers = (
        "STT",
        "Câu hỏi",
        "Chủ đề",
        "Mức độ",
        "Đáp án đúng",
        "Đúng",
        "Chọn sai",
        "Bỏ trống, tô nhiều ô",
        "Tỷ lệ đúng",
    )
    _table(sheet, row, headers, rows, {9: _PERCENT}, left=(2, 3, 5))
    sheet.freeze_panes = sheet.cell(row + 1, 1)
    sheet.print_title_rows = f"{row}:{row}"
    _page_setup(sheet, (6, 56, 24, 13, 36, 8, 8, 12, 10), landscape=True)


def write_report(
    path: Path, exam: Exam, results: Sequence[Result], stats: Sequence[QuestionStat]
) -> None:
    """`stats` xếp sẵn theo thứ tự muốn in, thường là câu sai nhiều lên trước."""
    book = Workbook()
    book.active.title = "Tổng hợp"
    _overview(book.active, exam, results)
    _people(book.create_sheet("Từng người"), exam, results)
    _questions(book.create_sheet("Câu hỏi"), exam, stats)
    book.save(path)
