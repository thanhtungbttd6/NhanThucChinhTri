"""Bộ câu hỏi mẫu đi kèm, biểu mẫu Excel và đọc câu hỏi từ Excel."""

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from openpyxl.worksheet.datavalidation import DataValidation

from app.core.questions import (
    FIELD_LABELS,
    LETTERS,
    LEVELS,
    OPTION_FIELDS,
    QuestionInput,
    content_key,
)
from app.core.vietnamese import fold, normalize_text
from app.importers.excel import (
    FIRST_ROW,
    find_columns,
    formula_fields,
    new_template,
    read_rows,
)
from app.paths import ASSETS

MAX_ROWS = 1000
_TEMPLATE_ROWS = 100
_WIDTHS = (28, 14, 50, 26, 26, 26, 26, 13, 40, 30, 30)
# Các cách ghi tiêu đề thường gặp ngoài tên trong biểu mẫu.
_ALIASES = {
    "noi dung cau hoi": "content",
    "noi dung": "content",
    "dap an": "answer",
    **{letter.lower(): name for letter, name in zip(LETTERS, OPTION_FIELDS, strict=True)},
    **{
        f"dap an {letter.lower()}": name
        for letter, name in zip(LETTERS, OPTION_FIELDS, strict=True)
    },
}


@dataclass
class QuestionRow:
    excel_row: int
    data: QuestionInput
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def sample_questions() -> list[QuestionInput]:
    items = json.loads((ASSETS / "questions.json").read_text(encoding="utf-8"))
    return [
        QuestionInput.clean(**item, **dict(zip(OPTION_FIELDS, item["options"], strict=True)))
        for item in items
    ]


def write_template(path: Path, topics: Iterable[str]) -> None:
    book = new_template(
        "Câu hỏi",
        "BIỂU MẪU NHẬP CÂU HỎI TRẮC NGHIỆM",
        "Điền từ dòng 5. Mỗi câu có 4 phương án và một đáp án đúng. "
        "Giải thích và nguồn có thể để trống.",
        tuple(zip(FIELD_LABELS.values(), _WIDTHS, strict=True)),
        rows=_TEMPLATE_ROWS,
    )
    sheet = book.active
    lists = book.create_sheet("Danh mục")
    lists.append(("Chủ đề", "Mức độ", "Đáp án"))
    names = [*topics]
    for row, name in enumerate(names, start=2):
        lists.cell(row, 1, name)
    for row, name in enumerate(LEVELS.values(), start=2):
        lists.cell(row, 2, name)
    for row, letter in enumerate(LETTERS, start=2):
        lists.cell(row, 3, letter)
    lists.column_dimensions["A"].width = 40
    last = FIRST_ROW + _TEMPLATE_ROWS
    # Cột B, C, I của trang câu hỏi có danh sách chọn sẵn. Chủ đề vẫn được gõ tên mới.
    for column, source, count, strict in (
        ("B", "A", len(names), False),
        ("C", "B", len(LEVELS), True),
        ("I", "C", len(LETTERS), True),
    ):
        if count:
            rule = DataValidation(
                "list", formula1=f"'Danh mục'!${source}$2:${source}${count + 1}", allow_blank=True
            )
            rule.showErrorMessage = strict
            sheet.add_data_validation(rule)
            rule.add(f"{column}{FIRST_ROW + 1}:{column}{last}")
    book.save(path)


def read_questions(
    path: Path, topics: Iterable[str] = (), existing: Iterable[str] = ()
) -> list[QuestionRow]:
    """Đọc và kiểm tra từng dòng. `existing` là nội dung các câu đã có trong ngân hàng."""
    rows = read_rows(path)
    names = {**_ALIASES, **{fold(text): name for name, text in FIELD_LABELS.items()}}
    required = ("topic", "level", "content", *OPTION_FIELDS, "answer")
    try:
        header, columns = find_columns(rows, names, required)
    except LookupError as error:
        raise ValueError(
            "Tệp thiếu cột cần có. Hãy tải biểu mẫu và điền theo đúng các cột trong mẫu."
        ) from error

    known_topics = {name.casefold() for name in topics}
    in_bank = {content_key(text) for text in existing}
    in_file: dict[str, int] = {}
    result: list[QuestionRow] = []
    for offset, raw in enumerate(rows[header + 1 :], start=header + 2):
        values = {name: raw[column] for name, column in columns.items()}
        if not any(normalize_text(value) for value in values.values()):
            continue
        if len(result) >= MAX_ROWS:
            raise ValueError(f"Tệp có hơn {MAX_ROWS} câu hỏi. Hãy chia thành nhiều tệp.")
        item = QuestionRow(offset, QuestionInput.clean(**values))
        item.errors += [f"{FIELD_LABELS[n]} đang là công thức" for n in formula_fields(values)]
        item.errors += item.data.errors().values()
        key = content_key(item.data.content)
        if key in in_file:
            item.errors.append(f"Trùng với dòng {in_file[key]}")
        elif key in in_bank:
            item.errors.append("Đã có trong ngân hàng")
        if key:
            in_file.setdefault(key, offset)
        if item.data.topic and item.data.topic.casefold() not in known_topics:
            item.warnings.append("Chủ đề mới, sẽ được tạo")
        result.append(item)
    if not result:
        raise ValueError("Tệp chưa có câu hỏi nào bên dưới hàng tiêu đề.")
    return result
