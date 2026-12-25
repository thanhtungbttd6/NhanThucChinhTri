from pathlib import Path

import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

from app.core.drafting import EXISTING
from app.demo.lecture import write_docx
from app.importers.lecture_file import read_lecture
from app.importers.word import read_word

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
W = nsdecls("w")


def numbered(document, text, level, number=90):
    paragraph = document.add_paragraph(text)
    mark = f'<w:numPr {W}><w:ilvl w:val="{level}"/><w:numId w:val="{number}"/></w:numPr>'
    paragraph._p.get_or_add_pPr().append(parse_xml(mark))


def auto_numbered_exam():
    """Đề dùng số thứ tự tự động của Word và bảng đáp án xếp ngang."""
    document = Document()
    numbering = document.part.numbering_part.element
    levels = "".join(
        f'<w:lvl w:ilvl="{n}"><w:start w:val="1"/><w:numFmt w:val="{shape}"/>'
        f'<w:lvlText w:val="{text}"/></w:lvl>'
        for n, (shape, text) in enumerate((("decimal", "Câu %1."), ("upperLetter", "%2.")))
    )
    numbering.insert(
        0, parse_xml(f'<w:abstractNum {W} w:abstractNumId="90">{levels}</w:abstractNum>')
    )
    numbering.append(parse_xml(f'<w:num {W} w:numId="90"><w:abstractNumId w:val="90"/></w:num>'))
    for question in range(1, 5):
        numbered(document, f"Nội dung câu giả số {question} hỏi điều gì?", 0)
        for option in ("một", "hai", "ba", "bốn"):
            numbered(document, f"Phương án {option} của câu {question}", 1)
    table = document.add_table(2, 5)
    for row, texts in enumerate((("Câu", *"1234"), ("Đáp án", *"BCAD"))):
        for column, text in enumerate(texts):
            table.cell(row, column).text = text
    return document


def test_old_and_new_word_files_give_the_same_text():
    new, _ = read_word(SAMPLES / "bai-giang-gia.docx")
    old, paged = read_word(SAMPLES / "bai-giang-gia.doc")
    assert [line.text for line in old] == [line.text for line in new]
    assert old[0].text == "BÀI 1. TRUYỀN THỐNG ĐƠN VỊ GIẢ" and not paged


@pytest.mark.parametrize("name", ["bai-giang-gia.doc", "bai-giang-gia.docx"])
def test_drafts_from_word(name):
    lecture = read_lecture(SAMPLES / name)
    ready = [d for d in lecture.drafts if d.kind == EXISTING]
    assert [d.item.answer for d in ready] == ["B", "B", "B"]
    assert len(lecture.drafts) > 10
    texts = [line.text for line in lecture.lines]
    for draft in lecture.drafts:
        assert draft.item.source == f"{name}, {draft.place}" and draft.place.startswith("đoạn ")
        assert not draft.source_text or draft.source_text in texts[draft.page - 1]


def test_automatic_numbers_and_horizontal_answer_table(tmp_path):
    path = tmp_path / "de.docx"
    auto_numbered_exam().save(str(path))
    drafts = read_lecture(path).drafts
    assert [d.item.answer for d in drafts] == list("BCAD")
    assert drafts[2].item.content == "Nội dung câu giả số 3 hỏi điều gì?"
    assert drafts[2].item.options[1] == "Phương án hai của câu 3"


def test_pages_saved_by_word_become_the_source(tmp_path):
    document = Document()
    document.add_paragraph("Đoạn giả ở trang đầu của tài liệu thử.")
    run = document.add_paragraph().add_run()
    run._r.append(parse_xml(f"<w:lastRenderedPageBreak {W}/>"))
    run.add_text("Đơn vị Sao Mai thành lập ngày 15 tháng 3 năm 1951 tại một vùng rừng núi.")
    path = tmp_path / "trang.docx"
    document.save(str(path))
    lecture = read_lecture(path)
    assert lecture.unit == "trang" and lecture.drafts[0].place == "trang 2"


def test_old_font_in_word_keeps_real_hyphens(tmp_path):
    document = Document()
    for _ in range(8):
        document.add_paragraph("Qu©n ®éi nh©n d©n ViÖt Nam ­íc tÝnh cã nhiÒu chiÕn sÜ, sè 5a-b")
    path = tmp_path / "cu.docx"
    document.save(str(path))
    lecture = read_lecture(path)
    assert lecture.converted
    assert lecture.lines[0].text == "Quân đội nhân dân Việt Nam ước tính có nhiều chiến sĩ, số 5a-b"


def test_damaged_word_files_explain_why(tmp_path):
    for name, data in (
        ("a.docx", b"PK rac"),
        ("b.doc", (SAMPLES / "bai-giang-gia.doc").read_bytes()[:3000]),
        ("c.doc", b"{\\rtf1 abc}"),
        ("d.docx", b""),
    ):
        path = tmp_path / name
        path.write_bytes(data)
        with pytest.raises(ValueError, match="Word"):
            read_lecture(path)


def test_written_sample_matches(tmp_path):
    path = tmp_path / "moi.docx"
    write_docx(path)
    assert len(read_word(path)[0]) == len(read_word(SAMPLES / "bai-giang-gia.docx")[0])
