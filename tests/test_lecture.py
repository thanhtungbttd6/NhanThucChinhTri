import pytest
from PySide6.QtGui import QPainter, QPdfWriter

from app.core.drafting import DATE, DEFINITION, EXISTING, NAME, NUMBER, draft_questions
from app.core.lecture import Line, clean_lines, decode_tcvn3, sentences
from app.core.questions import DRAFT, LETTERS, content_key
from app.data.database import Database
from app.data.question_repository import QuestionRepository
from app.demo.lecture import HEADER
from app.demo.lecture import write_pdf as write_lecture
from app.importers.lecture_file import page_picture, read_lecture, read_pages


def lines(text, page=1):
    return [Line(row, page) for row in text.splitlines()]


def right(item):
    return item.options[LETTERS.index(item.answer)]


@pytest.fixture(scope="module")
def lecture(app, tmp_path_factory):
    path = tmp_path_factory.mktemp("pdf") / "Bài giảng giả.pdf"
    write_lecture(path)
    return read_lecture(path)


# --- Dọn chữ ---


def test_repeated_header_and_page_numbers_are_removed():
    names = ("một", "hai", "ba", "bốn")
    pages = [f"{HEADER}\nNội dung của phần {x}.\nTrang {n}/4" for n, x in enumerate(names, 1)]
    pages[2] = "Báo cáo năm 2024\n" + pages[2]
    kept = [line.text for line in clean_lines(pages)]
    assert HEADER not in kept and not any(text.startswith("Trang") for text in kept)
    assert "Báo cáo năm 2024" in kept and len(kept) == 5


def test_wrapped_sentence_crosses_pages():
    rows = [
        Line("Câu văn này bị ngắt dòng ở giữa vì hết chiều rộng của trang giấy", 1),
        Line("và phần còn lại nằm ở trang sau. Câu thứ hai bắt đầu ở đây và cũng dài.", 2),
    ]
    found = sentences(rows)
    assert [s.page for s in found] == [1, 2]
    assert found[0].text.endswith("nằm ở trang sau.")


def test_abbreviations_do_not_split_sentences():
    found = sentences(lines("Buổi học do TS. Nguyễn Giả trình bày tại TP. Giả Định vào buổi sáng."))
    assert len(found) == 1


def test_old_font_is_decoded():
    old = "Qu©n ®éi nh©n d©n ViÖt Nam ­íc tÝnh cã nhiÒu chiÕn sÜ, còng thÞ x· chØ"
    pages, converted = decode_tcvn3([old * 5])
    assert converted
    assert pages[0].startswith("Quân đội nhân dân Việt Nam ước tính có nhiều chiến sĩ, cũng thị xã")
    modern = ["Quân đội nhân dân © 2024, đường kính 5 µm"]
    assert decode_tcvn3(modern) == (modern, False)


# --- Câu soạn sẵn ---


def test_existing_questions_with_answer_table(lecture):
    found = [d for d in lecture.drafts if d.kind == EXISTING]
    assert [d.item.answer for d in found] == ["B", "B", "B"]
    assert {d.page for d in found} == {3}
    assert found[0].item.options == ("1949", "1951", "1954", "1968")
    assert found[1].item.option_b == "Làm việc thống nhất theo điều lệnh và chế độ quy định"
    assert not any(d.problems for d in found)


def test_inline_answers_and_missing_answer():
    text = """Câu 1: Thủ đô giả tên là gì?
A. Một B. Hai C. Ba D. Bốn
Đáp án: C
Câu 2: Số nào lớn nhất?
A. 1
B. 2
C. 3
D. 4
Câu 3: Câu hỏi tự luận, hãy trình bày suy nghĩ của đồng chí."""
    drafts = draft_questions(lines(text), "a.pdf")
    assert [d.item.answer for d in drafts] == ["C", ""]
    assert drafts[0].item.option_d == "Bốn"
    assert drafts[1].problems == ["Đáp án phải là A, B, C hoặc D"]


def test_restarted_numbering_does_not_guess_answers():
    block = "Câu {n}. Hỏi điều {x}?\nA. a{x} B. b{x} C. c{x} D. d{x}\n"
    text = "".join(block.format(n=n, x=x) for x, n in enumerate((1, 2, 1, 2)))
    drafts = draft_questions(lines(text + "ĐÁP ÁN\n1.A 2.B 3.C"), "a.pdf")
    assert [d.item.answer for d in drafts] == [""] * 4


# --- Câu gợi ý ---


def test_suggestions_only_use_words_from_document(lecture):
    whole = content_key(" ".join(read_pages(lecture.path)))
    made = [d for d in lecture.drafts if d.kind != EXISTING]
    assert {d.kind for d in made} == {DEFINITION, DATE, NUMBER, NAME}
    for draft in made:
        assert not draft.problems
        assert content_key(right(draft.item)) in whole
        assert content_key(draft.source_text) in whole
        assert draft.item.explanation == draft.source_text
        assert draft.item.source == f"Bài giảng giả.pdf, trang {draft.page}"
        assert len({content_key(option) for option in draft.item.options}) == 4


def test_gap_restores_original_sentence(lecture):
    for draft in lecture.drafts:
        if draft.kind in (DATE, NUMBER, NAME):
            cloze = draft.item.content.split("chỗ trống: ", 1)[1]
            assert cloze.replace("……", right(draft.item)) == draft.source_text


def test_same_file_gives_same_questions(lecture):
    assert read_lecture(lecture.path).drafts == lecture.drafts


def test_dependent_or_document_numbers_are_not_asked():
    text = (
        "Điều này diễn ra vào năm 1950 tại một địa phương giả ở miền Bắc nước ta.\n"
        "Theo quy định tại Điều 25 của văn bản giả thì mọi người đều phải chấp hành nghiêm.\n"
    )
    assert draft_questions(lines(text), "a.pdf") == []


def test_repeated_answer_in_sentence_is_skipped():
    text = "Năm 1950 đơn vị giả ra đời và cũng trong năm 1950 đơn vị nhận nhiệm vụ đầu tiên."
    assert draft_questions(lines(text), "a.pdf") == []


# --- Tệp ---


def _latin_pdf(path, text):
    """PDF tối giản dùng phông chuẩn, giống tệp cũ gõ bằng phông .VnTime."""
    raw = text.encode("cp1252").replace(b"(", b"\\(").replace(b")", b"\\)")
    stream = b"BT /F1 12 Tf 40 700 Td (" + raw + b") Tj ET"
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R"
        b"/Resources<</Font<</F1 5 0 R>>>>>>",
        b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>",
    ]
    data, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(data))
        data += b"%d 0 obj%s endobj\n" % (number, body)
    table = b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    start = len(data)
    data += b"xref\n0 6\n0000000000 65535 f \n" + table
    data += b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % start
    path.write_bytes(data)


def test_old_font_pdf(tmp_path):
    path = tmp_path / "cu.pdf"
    _latin_pdf(
        path,
        "§¬n vÞ gi¶ ra ®êi ngµy 15/3/1951, ­íc tÝnh chØ cã rÊt Ýt c¸n bé; "
        "n­íc ta theo t­ t­ëng M¸c-Lªnin.",
    )
    lecture = read_lecture(path)
    assert lecture.converted
    assert lecture.drafts[0].source_text == (
        "Đơn vị giả ra đời ngày 15/3/1951, ước tính chỉ có rất ít cán bộ; "
        "nước ta theo tư tưởng Mác-Lênin."
    )


def test_unreadable_files_explain_why(tmp_path):
    broken = tmp_path / "hong.pdf"
    broken.write_bytes(b"khong phai pdf")
    with pytest.raises(ValueError, match="hỏng"):
        read_lecture(broken)
    with pytest.raises(ValueError, match="PDF"):
        read_lecture(tmp_path / "a.txt")
    foreign = tmp_path / "la.pdf"
    _latin_pdf(foreign, "This document has no Vietnamese words in it at all. " * 8)
    with pytest.raises(ValueError, match="phông"):
        read_lecture(foreign)
    scanned = tmp_path / "quet.pdf"
    writer = QPdfWriter(str(scanned))
    painter = QPainter(writer)
    painter.fillRect(10, 10, 500, 500, "gray")
    painter.end()
    with pytest.raises(ValueError, match="ảnh quét"):
        read_lecture(scanned)


def test_page_picture(lecture):
    picture = page_picture(lecture.path, 2, 600)
    assert picture.shape[1] in (600, 601) and picture.shape[2] == 3
    assert picture.min() < 100 < picture.max()


def test_saved_drafts_wait_for_approval(lecture, tmp_path):
    from dataclasses import replace

    database = Database(tmp_path / "t.db")
    bank = QuestionRepository(database)
    items = [replace(d.item, topic="Quân khu 3") for d in lecture.drafts if not d.problems]
    assert bank.add_missing(items) == len(items)
    assert {q.status for q in bank.questions()} == {DRAFT}
    assert bank.add_missing(items) == 0
    database.close()
