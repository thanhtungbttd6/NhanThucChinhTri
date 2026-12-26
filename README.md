# Phần mềm kiểm tra nhận thức chính trị

Ứng dụng Windows chạy offline, giúp cán bộ cấp đại đội tổ chức kiểm tra trắc nghiệm nhận thức chính trị: soạn ngân hàng câu hỏi, in đề, chấm phiếu tô từ ảnh chụp, lưu kết quả từng quân nhân và thống kê.

> **Trạng thái:** đã có màn hình chào, trang chủ, danh sách chiến sĩ, ngân hàng câu hỏi, đợt kiểm tra, tạo câu hỏi từ PDF và Word, chấm phiếu, thống kê và cài đặt. Phần đọc phiếu còn cần chỉnh theo ảnh chụp thật.

## Quy trình sử dụng

1. Nhập danh sách quân nhân và câu hỏi từ Excel, hoặc nạp bộ câu mẫu rồi duyệt.
2. Tạo đợt kiểm tra: chọn số câu theo chuyên đề và mức độ. Phần mềm rút câu, đảo câu và sinh nhiều mã đề.
3. In đề và phiếu trả lời. Phiếu của mỗi quân nhân có mã QR riêng.
4. Quân nhân tô kín đáp án trên phiếu bằng bút đen hoặc bút bi xanh.
5. Cán bộ thu phiếu, chụp phần khung đáp án rồi nhập ảnh vào phần mềm.
6. Phần mềm đọc phiếu và chấm điểm. Phiếu mờ, câu tô hai ô hoặc bỏ trống được đánh dấu. Cán bộ duyệt lần lượt từng chiến sĩ thì điểm mới được tính.
7. Xem thống kê, bảng xếp hạng, xuất Excel, in báo cáo.

## Chức năng

| Mục | Nội dung |
| --- | --- |
| Ngân hàng câu hỏi | Chia theo chủ đề và 3 mức độ; thêm, sửa, tìm, lọc, duyệt; nhập từ Excel, báo câu lỗi và câu trùng; có sẵn 300 câu mẫu |
| Câu hỏi từ tài liệu | Đọc bài giảng PDF, Word (`.docx`, `.doc`), lấy câu trắc nghiệm soạn sẵn và gợi ý câu mới; xem chỗ nguồn, sửa, chọn câu rồi lưu ở trạng thái Chờ duyệt |
| Đợt kiểm tra | Danh sách các đợt; chọn người dự, số câu (5–60), số mã đề (1–8), tỷ lệ chủ đề và mức độ; xuất PDF đề, phiếu trả lời có tên từng người và đáp án |
| Chấm phiếu | Chỉ hiện đợt chưa chấm xong. Nhập nhiều ảnh JPG, PNG hoặc PDF một lần, tự nhận người qua mã QR, đọc được bút đen và bút bi xanh; cửa sổ duyệt từng chiến sĩ, sửa ô tô ngay trên ảnh; nhập tay khi thiếu ảnh; kết thúc chấm khi có người vắng |
| Quân nhân | Danh sách đại đội theo trung đội, tiểu đội; điểm trung bình và mức độ nhận thức dưới tên; lịch sử từng người |
| Thống kê | Hai mục **Từng đợt** và **Chung các đợt**: tỷ lệ giỏi, khá, đạt, không đạt; bảng xếp hạng; so sánh đơn vị, chủ đề, mức độ; câu hay sai; lịch sử từng người; báo cáo Excel |
| Cài đặt | Mức điểm xếp loại, tên đơn vị, âm thanh, sao lưu và phục hồi, dữ liệu mẫu |

Câu hỏi tạo từ tài liệu dựa trên quy tắc (mốc thời gian, số liệu, tên riêng, khái niệm), không dùng AI trên mạng. Câu nháp **phải được cán bộ duyệt** mới vào ngân hàng. Phương án sai lấy từ chỗ khác trong tài liệu hoặc số liệu gần đúng, nên có thể trùng ý với đáp án: cần đọc kỹ trước khi duyệt. Tệp gõ bằng phông `.VnTime` được đổi sang Unicode; PDF chỉ gồm ảnh quét chưa đọc được. Tệp Word không cần máy cài Word; riêng `.doc` không đọc được số thứ tự tự động (Câu 1, A, B…), gặp trường hợp này hãy lưu lại thành `.docx`.

## Bộ câu hỏi mẫu

`assets/questions.json` có 300 câu, soạn từ văn bản và báo chí đã công bố, mỗi câu có giải thích và nguồn. Bấm **Câu mẫu** trong Ngân hàng câu hỏi để nạp. Câu nạp vào ở trạng thái **Chờ duyệt**: cán bộ phải đối chiếu đáp án với văn bản đang có hiệu lực rồi mới duyệt.

## Yêu cầu máy

- Windows 10 hoặc 11, bản 64-bit. Người dùng cuối không cần cài Python.
- Máy in và điện thoại hoặc máy ảnh để chụp phiếu.

## Chạy từ mã nguồn (Windows, VS Code)

Cần cài sẵn [Git](https://git-scm.com/download/win) và [Python 3.13 bản 64-bit](https://www.python.org/downloads/windows/).

Lần đầu:

```powershell
git clone -b claude/project-thread-bg0hpq https://github.com/thanhtungbttd6/NhanThucChinhTri.git
cd NhanThucChinhTri
.\chay.bat
```

`chay.bat` tự tạo `.venv`, tải thư viện rồi mở phần mềm. Thư viện chỉ tải lại khi `requirements.txt` thay đổi. Trong VS Code, mở thư mục này và bấm **F5** cũng chạy như vậy.

Các lần sau, lấy bản mới rồi chạy:

```powershell
git pull
.\chay.bat
```

Dữ liệu nằm trong `%LOCALAPPDATA%\NhanThucChinhTri`. Thư mục `backups` ở đó giữ bản sao (không kèm ảnh phiếu) của 10 ngày dùng gần nhất. Muốn có bản đầy đủ kèm ảnh, dùng **Cài đặt > Sao lưu ngay**.

### Xem thử bằng dữ liệu mẫu

Bấm biểu tượng nhỏ ở góc trên bên phải cửa sổ (hoặc **Ctrl+D**), bấm lần nữa để về dữ liệu của mình. Trong Cài đặt cũng có nút **Xem dữ liệu mẫu**. Biểu tượng màu cam là đang xem dữ liệu mẫu, màu xám là dữ liệu của bạn.

Dữ liệu mẫu có 40 chiến sĩ giả ở 3 trung đội, 300 câu hỏi mẫu đã duyệt, 4 đợt đã chấm đủ người và 1 đợt chưa chấm (5 người, 3 mã đề, 20 câu). Dữ liệu này nằm riêng trong thư mục `du-lieu-mau`, không lẫn vào dữ liệu của đơn vị. Trong dữ liệu của đơn vị, câu mẫu vẫn phải được cán bộ duyệt.

Các hộp chọn tệp mở sẵn ở thư mục `tep-mau`: 5 ảnh phiếu JPG, PNG của đợt chưa chấm, PDF đề, phiếu của một người, đáp án cho cán bộ, bài giảng PDF và Word, danh sách Excel. Mở thư mục này bằng nút **Mở đề, phiếu và ảnh mẫu** trong Cài đặt.

Muốn có ảnh phiếu giả cho đợt mới nhất trong dữ liệu của mình, lưu vào `data\anh-phieu-gia`:

```powershell
.venv\Scripts\python tools\fake_photos.py
```

## Tạo bộ cài gửi khách

Làm trên máy Windows đã chạy được `chay.bat`.

1. Cài [Inno Setup](https://jrsoftware.org/isdl.php) một lần, bấm Next tới hết.
2. `git pull`, rồi bấm đúp **`dong-goi.bat`** và đợi vài phút.
3. Gửi khách tệp `dist\CaiDat-KiemTraNhanThuc-1.0.0.exe`. Bộ cài có sẵn dữ liệu mẫu, không cần Python và không cần quyền quản trị.

Chưa cài Inno Setup thì kết quả là tệp `.zip`: khách giải nén rồi mở `KiemTraNhanThuc.exe`.

Ra bản mới: tăng `__version__` trong `app/__init__.py` rồi đóng gói lại. Khách cài đè, dữ liệu và license vẫn giữ nguyên.

### Cấp license key

Mỗi key chỉ dùng cho một máy, gắn với UUID của máy và kiểm tra không cần mạng. Chạy từ mã nguồn thì không hỏi key.

1. Khách mở phần mềm lần đầu, bấm **Sao chép** rồi gửi UUID cho bạn.
2. Bạn bấm đúp **`cap-license.bat`**, dán UUID, bấm **Tạo key**.
3. Gửi khách key hoặc tệp `license.key`. Khách dán vào rồi bấm **Kích hoạt**.

Khóa bí mật tự sinh ở lần chạy đầu, nằm trong `%LOCALAPPDATA%\NhanThucChinhTri-CapLicense`, cùng sổ các key đã cấp. **Hãy chép thư mục này ra USB cất riêng, không gửi cho ai và không đưa lên GitHub.** Mất khóa thì không cấp thêm được key cho các bản đã gửi. Đóng gói ở máy khác thì chép thư mục này sang trước, để key cũ vẫn dùng được.

Mỗi lần đẩy mã lên GitHub, quy trình "Bản Windows" tự kiểm thử, tạo bộ cài, cài thử và kích hoạt thử bằng một khóa dùng một lần.

## Công nghệ

Python, PySide6 (giao diện), SQLite (dữ liệu), OpenCV (đọc phiếu), PyInstaller (đóng gói). Phông chữ Be Vietnam Pro (OFL), icon Lucide (ISC). Quy ước thiết kế và viết mã nằm trong [CLAUDE.md](CLAUDE.md).

## An toàn dữ liệu

- Ứng dụng không kết nối mạng. Dữ liệu nằm trong một tệp trên máy của đơn vị.
- Không đưa danh sách quân nhân, tên đơn vị thật, ảnh phiếu, câu hỏi hay tài liệu nội bộ lên kho mã nguồn. Thư mục `samples/` chỉ chứa dữ liệu giả.
