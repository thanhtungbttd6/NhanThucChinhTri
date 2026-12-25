# CLAUDE.md

Ứng dụng Windows offline: kiểm tra trắc nghiệm nhận thức chính trị cấp đại đội. Luồng chính: ngân hàng câu hỏi → tạo đề → in giấy → chụp phiếu tô → chấm → thống kê. Phạm vi chức năng xem `README.md`.

Trả lời người dùng và viết chữ trên giao diện bằng tiếng Việt. Tên biến, hàm, bảng dữ liệu dùng tiếng Anh.

## Quy tắc bắt buộc

- **Offline:** không gọi mạng khi chạy. Phông chữ, icon, thư viện đều đóng kèm.
- **Dữ liệu thật không vào Git:** không commit danh sách quân nhân, tên đơn vị thật, ảnh phiếu, câu hỏi nội bộ, tệp `.db`. Test và `samples/` chỉ dùng dữ liệu giả. Ngoại lệ: `assets/questions.json` được nêu Quân khu 3, Sư đoàn 395 theo nguồn đã công bố.
- **Không mất bài, không sai điểm:** ghi dữ liệu trong transaction; sao lưu tệp dữ liệu trước khi đổi cấu trúc bảng.
- **Không tự bịa nội dung chính trị:** câu tạo từ PDF, Word ở trạng thái `draft`, kèm tên tệp và số trang (hoặc số đoạn) nguồn. Chỉ câu cán bộ đã duyệt mới được đưa vào đề.
- **Giấy phép:** không thêm PyMuPDF (AGPL), Qt Charts hay gói `PySide6` đầy đủ (chỉ dùng `PySide6-Essentials`). Biểu đồ tự vẽ bằng `QPainter`.

## Công nghệ

Python 3.12–3.13 64-bit, PySide6 Widgets, `sqlite3` có sẵn, OpenCV, PyInstaller dạng thư mục (`--onedir`, mở nhanh hơn `--onefile`). Phiên bản khóa trong `requirements.txt`; chỉ thêm thư viện khi thật cần.

## Cấu trúc

```
main.py          điểm khởi chạy
app/core/        nghiệp vụ thuần Python: tạo đề, chấm điểm, thống kê (không import Qt)
app/data/        SQLite: schema, migration, truy vấn
app/sheet/       bố cục phiếu, in phiếu, đọc phiếu từ ảnh
app/importers/   Excel, Word, PDF
app/exporters/   báo cáo Excel
app/demo/        dữ liệu mẫu: người, bài làm, ảnh phiếu, bài giảng giả
app/ui/          cửa sổ, trang, thành phần dùng chung, theme.py
assets/          phông chữ, icon SVG, hình minh họa
samples/         tệp mẫu, dữ liệu giả
tools/           tạo âm thanh, icon, dữ liệu giả, chụp màn hình
tests/
```

`app/ui` gọi `app/core` và `app/data`, không có chiều ngược lại. Câu SQL chỉ nằm trong `app/data`.

## Quy tắc nghiệp vụ

- Điểm = số câu đúng ÷ tổng số câu × 10. Bỏ trống hoặc tô nhiều ô tính là sai.
- Xếp loại theo điểm **chưa làm tròn**; so sánh bằng phân số hoặc số nguyên, không dùng `float`.
- Mức giỏi, khá, đạt đọc từ cài đặt (tạm đặt 8, 7, 5), không viết cứng trong mã. Mỗi đợt lưu lại mức điểm lúc thi, nên đổi cài đặt không làm đổi kết quả cũ.
- Khi sinh đề, lưu nguyên văn câu hỏi, thứ tự phương án và đáp án vào đợt đó. Sửa ngân hàng không ảnh hưởng đề đã sinh.
- Tỷ lệ đạt = số người đạt ÷ số người đã thi. Người vắng thống kê riêng.
- Thống kê chỉ tính phiếu `confirmed = 1`. Câu hỏi đếm theo phương án gốc, không theo chữ cái in trên từng mã đề.
- Phục hồi: kiểm tra bản sao ở thư mục tạm, lưu dữ liệu hiện tại vào `backups`, rồi mới thay.
- Thi lại tạo bài mới, không ghi đè. Nhập trùng phiếu thì hỏi, không tự thay.

- Mỗi đợt rút một bộ câu, các mã đề chỉ đảo thứ tự câu và phương án. Tỷ lệ chủ đề và mức độ phải khớp chính xác; không ghép được thì báo, không tự hạ yêu cầu.
- Câu hỏi: 4 phương án, 1 đáp án đúng, 3 mức độ (Nhận biết, Thông hiểu, Vận dụng). Câu mẫu và câu nhập Excel vào ở trạng thái `draft`; mọi câu mẫu phải có nguồn.
- Câu từ tài liệu: `importers/lecture_file.py` đọc PDF, `importers/word.py` đọc `.docx` và `.doc` không cần Word, `core/lecture.py` dọn chữ, `core/drafting.py` tạo câu nháp. Đáp án và câu dẫn phải là nguyên văn trong tài liệu; tài liệu không ghi đáp án thì để trống, không đoán.
- Danh sách chiến sĩ: chỉ họ tên và đơn vị là bắt buộc. Tên xếp theo tên gọi trước; cấp bậc xếp theo quân hàm. Nhập Excel bỏ qua dòng lỗi, báo số dòng, không nhập trùng họ tên và quê quán trong cùng đơn vị.
- Dữ liệu mẫu nằm ở thư mục riêng `du-lieu-mau` với tệp `data.db` riêng; `ui/session.py` chuyển qua lại bằng cách mở cửa sổ mới. Không bao giờ ghi dữ liệu mẫu vào dữ liệu của đơn vị.
- Khi đã có bảng bài làm: không xóa hẳn chiến sĩ có lịch sử kiểm tra, chỉ ẩn khỏi danh sách.

## Phiếu trả lời và đọc ảnh

- Bố cục phiếu (tính bằng mm) khai báo ở **một nơi**; phần in và phần đọc cùng dùng.
- Bốn góc khung có mã ArUco `DICT_4X4_50` 12 mm: id 0–3 cho phiếu 30 câu, 4–7 cho 45 câu, 8–11 cho 60 câu. Họ tên, đơn vị, mã đề nằm trong khung. Mã QR ở cạnh trên bên phải, chỉ chứa mã số nội bộ, không chứa họ tên. Mã QR và mã góc không được chạm ô tô.
- Các bước đọc: tìm 4 mã góc → nắn phẳng (8 px/mm) → chia cho nền để khử bóng → đo độ đen từng ô → đọc QR.
- QR có thể không đọc được dù ô tô vẫn rõ: in thêm mã số bằng chữ và cho cán bộ chọn người thủ công.
- Phiếu thiếu mã góc, câu bỏ trống, câu tô nhiều ô hoặc độ đen lưng chừng đưa vào danh sách "Cần xem lại". Không đoán im lặng.
- Ô có mực từ 50% diện tích là đã tô, 20–50% là lưng chừng (`core/grading.py`). Mới thử bằng ảnh giả, cần chỉnh lại theo ảnh thật.
- Phiếu có câu cần xem lại được ghi ngay nhưng `confirmed = 0`, chưa tính vào thống kê cho đến khi cán bộ xác nhận.
- Ảnh đã nắn phẳng lưu ở thư mục `scans` cạnh tệp dữ liệu, tên là id bài.
- Xử lý ảnh ở luồng nền (`ScanJob`), từng ảnh một để tiết kiệm bộ nhớ; ghi dữ liệu ở luồng chính.
- Đọc ảnh bằng `np.fromfile` + `cv2.imdecode`, vì `cv2.imread` có thể lỗi với đường dẫn tiếng Việt trên Windows.

## Giao diện

Hiện đại, nghiêm túc, dễ đọc, không trang trí thừa.

- **Không dùng sidebar.** Trang chủ đặt các chức năng thành lưới thẻ ở giữa; mỗi thẻ có icon, tên và một dòng mô tả. Trang con có nút quay về trang chủ ở trên cùng.
- Màu khai báo trong `app/ui/theme.py`, không viết mã màu ở nơi khác:

| Vai trò | Màu |
| --- | --- |
| Nền / bề mặt thẻ / viền | `#F5F4F0` / `#FFFFFF` / `#E3E1D9` |
| Chữ chính / chữ phụ | `#1F1E1B` / `#66635B` |
| Cam nhấn: nút chính, mục đang chọn | `#E08A66`, nền nhạt `#FBEDE5` |
| Xanh rêu phụ, dùng ít: tiêu đề nhóm, trạng thái đạt | `#3F5B4B`, nền nhạt `#E8EEEA` |
| Không đạt, lỗi | `#B3402E` |

- Chữ trên nền cam dùng màu chữ chính, không dùng trắng (thiếu tương phản).
- Phông Be Vietnam Pro (giấy phép OFL), cỡ nội dung tối thiểu 14 px.
- Icon SVG nét đều, cùng một bộ; không dùng emoji. Không chỉ dùng màu để phân biệt trạng thái.
- Dùng được ở 1366×768 và ở tỷ lệ hiển thị Windows 125%, 150%.
- Trang mở ra luôn ở trạng thái mặc định: `MainWindow.show_page` gọi `reset()`. Trang có việc dở khai báo `may_leave()` để hỏi trước khi rời đi hoặc đóng phần mềm.
- Danh sách dài dùng `QAbstractTableModel`, không tạo widget cho từng dòng.

- Bảng dùng `table.RowModel`, `RowDelegate`, `RowTable`, `EmptyState`; biểu mẫu, xem trước Excel và danh mục tên dùng `forms.py`.
- Dùng lại thành phần có sẵn: `widgets.button`, `Panel`, `FeatureCard`, `PageHeader`; `dialogs.inform`, `confirm`, `toast`, `OverlayDialog`. Không dùng `QMessageBox` khi cửa sổ chính đã mở.
- Biểu đồ nằm trong `charts.py`, màu mức xếp loại là `theme.CHART_GRADES`, có chú thích và số liệu khi rê chuột.
- Bóng đổ vẽ qua `paint_card`, không dùng `QGraphicsDropShadowEffect` (làm mờ chữ và chậm).
- Âm thanh gọi qua `sound.play`; hộp thoại và nút đã tự phát tiếng. Chỉ có tiếng trên Windows (`winsound`).

## Lệnh

```bash
python -m pip install -r requirements.txt
python main.py                         # người dùng chạy bằng chay.bat hoặc F5 trong VS Code
python -m pytest -q tests/test_x.py   # chạy test liên quan trước, cả bộ khi xong việc
ruff check . && ruff format .
python tools/screenshots.py /tmp/anh            # chụp mọi màn hình ở 1366×728
python tools/screenshots.py /tmp/anh 1093 583 1.25   # màn hình nhỏ, tỷ lệ 125%
```

Trên Linux không có màn hình: đặt `QT_QPA_PLATFORM=offscreen` và cài `libegl1 libgl1 libxkbcommon0 libdbus-1-3 libfontconfig1`. PyInstaller không đóng gói chéo: bản `.exe` phải tạo trên Windows.

## Cách làm việc

- Làm từng chức năng chạy được trọn vẹn rồi mới sang chức năng sau.
- Bắt buộc có test cho: chấm điểm và ranh giới xếp loại, sinh đề, thống kê, đọc phiếu.
- Sửa giao diện xong phải chụp màn hình và xem lại trước khi báo hoàn thành.
- Giữ tệp này ngắn; cập nhật khi quyết định thay đổi.
