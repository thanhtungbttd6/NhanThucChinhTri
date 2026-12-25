"""Bài giảng giả để thử chức năng Tạo câu hỏi. Đơn vị và số liệu đều là bịa."""

from pathlib import Path

from docx import Document
from docx.enum.text import WD_BREAK
from PySide6.QtCore import QMarginsF, QRectF, Qt
from PySide6.QtGui import QFont, QPageLayout, QPageSize, QPainter, QPdfWriter

HEADER = "Tài liệu học tập giả, chỉ dùng để thử phần mềm"
PAGES = (
    """BÀI 1. TRUYỀN THỐNG ĐƠN VỊ GIẢ
I. Quá trình hình thành
Đơn vị Sao Mai thành lập ngày 15 tháng 3 năm 1951 tại một vùng rừng núi, ban đầu chỉ có 34 cán bộ, \
chiến sĩ và rất ít vũ khí.
Đến ngày 20 tháng 8 năm 1954, đơn vị hoàn thành nhiệm vụ đầu tiên và được giao xây dựng doanh trại \
mới. Trong năm 1968, đơn vị tổ chức huấn luyện cho 1.250 chiến sĩ mới. Điều này rất có ý nghĩa.
II. Khái niệm
Kỷ luật tự giác là việc mỗi người chủ động chấp hành quy định mà không cần nhắc nhở.
Dân chủ cơ sở là việc mọi thành viên được bàn bạc và tham gia ý kiến vào công việc chung.
Tinh thần đoàn kết là sự gắn bó, giúp đỡ nhau của các thành viên trong tập thể.
Nếp sống chính quy là cách sinh hoạt, làm việc thống nhất theo điều lệnh và chế độ quy định.
Phong trào thi đua là hoạt động có tổ chức nhằm động viên mọi người hoàn thành tốt nhiệm vụ.""",
    """III. Kết quả
Năm 2024, đơn vị trồng 3.500 cây xanh và giúp dân sửa chữa 12 km đường liên thôn. Tỷ lệ quân nhân \
đạt khá, giỏi trong học tập chính trị là 85%, cao hơn chỉ tiêu đề ra.
Đại hội Đoàn cơ sở lần thứ VIII xác định 5 nhiệm vụ trọng tâm của nhiệm kỳ mới.
Phong trào “Mỗi ngày một việc tốt” được phát động từ tháng 5 năm 2019. Phong trào “Doanh trại \
xanh” thu hút 420 người tham gia. Phong trào “Giờ thứ chín” giúp đơn vị tiết kiệm nhiều vật tư. \
Phong trào “Tủ sách chiến sĩ” quyên góp được 2.300 cuốn sách.""",
    """CÂU HỎI ÔN TẬP
Câu 1. Đơn vị Sao Mai thành lập năm nào?
A. 1949 B. 1951
C. 1954 D. 1968
Câu 2: Nếp sống chính quy thể hiện ở nội dung nào sau đây?
A. Sinh hoạt tùy theo sở thích của từng người
B. Làm việc thống nhất theo điều lệnh
và chế độ quy định
C. Chỉ thực hiện khi có người kiểm tra
D. Không cần thời gian biểu
Câu 3. Kỷ luật tự giác cần điều gì?
a) Luôn có người nhắc
b) Chủ động chấp hành quy định
c) Chờ khen thưởng
d) Chỉ làm việc dễ
ĐÁP ÁN
1. B  2. B  3. B""",
)


def write_pdf(path: Path, pages=PAGES, family="Be Vietnam Pro") -> None:
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(20, 15, 20, 15), QPageLayout.Unit.Millimeter)
    writer.setResolution(150)
    painter = QPainter(writer)
    painter.setFont(QFont(family, 12))
    width, height = writer.width(), writer.height()
    for number, text in enumerate(pages, start=1):
        if number > 1:
            writer.newPage()
        center = Qt.AlignmentFlag.AlignHCenter
        painter.drawText(QRectF(0, 0, width, 40), center, HEADER)
        flags = Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
        painter.drawText(QRectF(0, 70, width, height - 140), flags, text)
        painter.drawText(QRectF(0, height - 40, width, 40), center, str(number))
    painter.end()


def write_docx(path: Path, pages=PAGES) -> None:
    document = Document()
    document.styles["Normal"].font.name = "Times New Roman"
    document.sections[0].header.paragraphs[0].text = HEADER
    for number, text in enumerate(pages):
        if number:
            document.paragraphs[-1].add_run().add_break(WD_BREAK.PAGE)
        for row in text.splitlines():
            document.add_paragraph(row)
    document.save(str(path))
