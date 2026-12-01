# F0-Mentor · Trợ lý giải thích thị trường · STT 14

**[Tải Academic Offline cho Windows](https://github.com/quangtruong229/F0-Mentor-Academic/releases/download/academic-one-command-2026-12-01-v2/F0-Mentor-Complete-Submission.zip)** · **[Tải Full Connected v2 cho Windows](https://github.com/quangtruong229/F0-Mentor-Academic/releases/download/full-connected-2026-12-01-v2/F0-Mentor-Full-Connected.zip)**

F0-Mentor giúp nhà đầu tư cá nhân mới đọc biểu đồ, hiểu chỉ báo và đối chiếu diễn biến cổ phiếu với thị trường. **Tổng quan thị trường** cho thấy độ rộng và trạng thái chung. **Phân tích cổ phiếu** giải thích xu hướng, động lượng, biến động và chất lượng dữ liệu của từng mã. **So sánh cổ phiếu** đặt các mã cạnh nhau ở cùng phiên. **AI Mentor** giải thích kết quả bằng số liệu, bằng chứng và cơ sở tri thức.

Nguồn dữ liệu là **SSI FastConnect DATA**. Hai phiên bản dùng cùng Financial Engine V4.1, Knowledge Base V1.2 và phương pháp phân tích. Sản phẩm không tự động đưa khuyến nghị mua/bán và không thực hiện giao dịch.

## Chọn phiên bản

Academic Offline phù hợp để trải nghiệm và chấm đồ án ngay khi chưa có tài khoản SSI. Full Connected giữ các chức năng phân tích và kết nối trực tiếp với SSI bằng khóa DATA của người dùng.

| Chức năng | Academic Offline | Full Connected v2 |
|---|---|---|
| Dữ liệu lịch sử | Snapshot 30/11/2026 | Cùng snapshot khởi tạo |
| Tổng quan thị trường | Có | Có |
| Phân tích kỹ thuật | Có | Có |
| So sánh cổ phiếu | Cùng phiên | Cùng phiên |
| AI Mentor | Giải thích offline | Mặc định giải thích offline |
| Replay | Tick SSI đã lưu | Tick đã lưu và tick thu thập thêm |
| Kiểm chứng tài chính | Có | Có |
| Realtime SSI | Giá đã lưu và thời điểm gốc | Cập nhật theo yêu cầu cho mã đang chọn |
| Cập nhật EOD | Dữ liệu đến ngày chốt | Gửi yêu cầu khi đã cấp quyền |
| Lưu dữ liệu mới | Snapshot cố định | Tick và EOD lưu riêng trên máy người dùng |
| Cập nhật theo lịch | Không có | Tùy chọn, người dùng chủ động xác nhận |
| API key | Không cần | Dùng khóa SSI DATA riêng cho các chức năng kết nối |
| Internet | Cần khi tải và cài thư viện lần đầu | Cần khi tải, cài thư viện hoặc gọi SSI |
| Dùng offline | Có sau khi cài đủ | Có cho phân tích, Mentor và Replay từ dữ liệu đã lưu |

Bộ dữ liệu 30/11/2026 gồm **412 mã, 545.387 nến cổ phiếu, 2.902 quan sát chỉ số, 1.451 phiên Tổng quan, 3.296 hồ sơ phân tích lưu sẵn và 510 tick SSI**.

## Academic Offline

Windows 64 bit, Python 3.12. Dự trù 2 GiB trống cho lần đầu.

1. Mở **Windows PowerShell**.
2. Dán nguyên dòng dưới đây rồi nhấn Enter.
3. Nếu cần Python 3.12, làm theo thông báo. Bộ cài hỏi trước khi dùng winget.
4. Chờ Dashboard tự mở. Giữ PowerShell mở khi sử dụng và nhấn **Ctrl+C** để dừng.

```powershell
& { $ErrorActionPreference='Stop'; $root=Join-Path $env:LOCALAPPDATA 'F0-Mentor-Academic'; [IO.Directory]::CreateDirectory($root) | Out-Null; $script=Join-Path $root 'bootstrap-0d9a2e781d7d.ps1'; $sha='0d9a2e781d7d0911f5bec4fc236ee9baed466c1465367a731b56e504618de869'; if (!(Test-Path -LiteralPath $script -PathType Leaf)) { $part="$script.$([guid]::NewGuid().ToString('N')).part"; try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 45 -Uri 'https://github.com/quangtruong229/F0-Mentor-Academic/releases/download/academic-one-command-2026-12-01-v2/bootstrap_academic.ps1' -OutFile $part; if ((Get-FileHash -LiteralPath $part -Algorithm SHA256).Hash -ine $sha) { throw 'Bootstrap SHA-256 mismatch.' }; [IO.File]::Move($part,$script) } finally { if (Test-Path -LiteralPath $part -PathType Leaf) { Remove-Item -LiteralPath $part -Force } } }; if ((Get-FileHash -LiteralPath $script -Algorithm SHA256).Hash -ine $sha) { throw 'Cached bootstrap SHA-256 mismatch. Rename the cached script and rerun.' }; Unblock-File -LiteralPath $script; & powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File $script; if ($LASTEXITCODE -ne 0) { throw 'F0-Mentor setup did not complete. See the message above.' } }
```

**Cách dự phòng.** [Tải Complete Submission ZIP](https://github.com/quangtruong229/F0-Mentor-Academic/releases/download/academic-one-command-2026-12-01-v2/F0-Mentor-Complete-Submission.zip), giải nén toàn bộ rồi nhấp đúp `START_ACADEMIC.bat`. Cài Python 3.12 trước nếu chưa có. Sau khi tải và cài thư viện lần đầu, có thể khởi chạy và sử dụng offline.

## Full Connected v2

### Bước 1 · Tải và giải nén

[Tải Full Connected v2 ZIP](https://github.com/quangtruong229/F0-Mentor-Academic/releases/download/full-connected-2026-12-01-v2/F0-Mentor-Full-Connected.zip) và giải nén **toàn bộ**, ví dụ vào `D:\F0-Mentor-Full-Connected`. Cài Python 3.12 64 bit nếu chưa có và dự trù 3 GiB trống.

### Bước 2 · Khai báo SSI

Nhấp đúp `CONFIGURE_SSI.bat`. Trình cấu hình tạo tệp khi cần và mở đúng `.env` bằng Notepad. Thay giá trị mẫu bằng khóa DATA **của chính bạn**, rồi nhấn **Ctrl+S**. Tệp đã có được giữ nguyên. Nếu thư mục cấu hình chỉ có `.env.txt`, công cụ sao chép sang `.env` và giữ bản gốc.

```dotenv
SSI_API_KEY=YOUR_REST_CONSUMER_ID
SSI_API_SECRET=YOUR_REST_CONSUMER_SECRET
SSI_WS_API_KEY=YOUR_WS_CONSUMER_ID
SSI_WS_API_SECRET=YOUR_WS_CONSUMER_SECRET
F0_EOD_LIVE_APPROVED=0
AI_MENTOR_ENABLED=false
AI_EXTERNAL_DATA_ALLOWED=false
```

- **REST DATA** dùng cặp ConsumerID/ConsumerSecret đầu để lấy dữ liệu cuối ngày. **WebSocket DATA** dùng cặp riêng để lấy bản tin giao dịch trong phiên.
- **`F0_EOD_LIVE_APPROVED`** đặt `0` khi chưa muốn gửi yêu cầu EOD thủ công.
- **`AI_MENTOR_ENABLED=false`** giữ Mentor ở chế độ offline. **`AI_EXTERNAL_DATA_ALLOWED=false`** giữ dữ liệu thị trường tại máy. Tệp cấu hình nằm ngoài cây mã nguồn và gói nộp.

### Bước 3 · Khởi chạy

Nhấp đúp `START_FULL.bat`. Launcher kiểm Python, thư viện, bộ dữ liệu và cấu hình rồi mở Dashboard trên localhost. Nếu chưa có khóa SSI, bạn vẫn xem được lịch sử, Mentor offline và Replay. Sau khi sửa cấu hình, đóng và mở lại launcher. Trạng thái “đã điền đủ” chỉ xác nhận thông tin có trong tệp. SSI xác thực khi bạn gửi yêu cầu.

Nếu muốn chạy thủ công, mở PowerShell ngay tại **gốc thư mục đã giải nén** và chạy các lệnh sau.

```powershell
.\INSTALL_REQUIREMENTS.bat --called
if ($LASTEXITCODE -ne 0) { throw 'Cài thư viện thất bại' }
Set-Location -LiteralPath '.\F0-Mentor-Final'
& .\.venv\Scripts\python.exe -B -m scripts.full_connected app
```

### Bước 4 · Xem giá trong phiên

Vào **Phân tích cổ phiếu**, chọn mã và **ngày EOD mới nhất**. Trong phiên HOSE hợp lệ, nhấn **Cập nhật giá** rồi xem giá và thời điểm bản tin trong **Giá trong phiên và nguồn**. Mở **Phát lại tick** để xem cả khối lượng khớp của từng bản tin đã lưu. App chỉ yêu cầu giá cho mã đang chọn khi bạn bấm nút.

| Trạng thái | Cách đọc |
|---|---|
| **LIVE** | Có bản tin mới đủ điều kiện, đúng mã và còn mới theo kiểm tra của app. |
| **LAST_KNOWN** | Giá giao dịch đã lưu gần nhất, kèm thời điểm gốc. |
| **UNAVAILABLE** | Chưa có bản tin đủ điều kiện. Giá đóng cửa EOD, nếu có, hiển thị riêng. |
| **REPLAY** | Phát lại bản tin đã lưu theo trình tự thời gian. |

### Bước 5 · Cập nhật cuối ngày (EOD)

1. Chạy lại `CONFIGURE_SSI.bat`, đổi `F0_EOD_LIVE_APPROVED` từ `0` thành `1`, nhấn **Ctrl+S** rồi khởi động lại.
2. Sau **16:00 ICT** trong ngày HOSE đã xác minh, mở **Cập nhật dữ liệu → Yêu cầu cập nhật EOD**. Lịch đi kèm đã xác minh năm 2026.
3. Xem trạng thái và **Phiên công bố gần nhất**. Thông báo tiếp nhận xác nhận lệnh đã được chuyển cho tác vụ. Phiên mới chỉ xuất hiện sau khi qua kiểm tra chất lượng, gồm độ phủ xác minh tối thiểu **89%**.
4. Đặt lại `0` và khởi động lại để tắt quyền cập nhật thủ công. Bạn có thể tự thiết lập lịch Windows nếu muốn. [Cách bật và tắt lịch tùy chọn](delivery/windows/FULL_CONNECTED.md#lên-lịch-eod-tùy-chọn)

## Khắc phục lỗi thường gặp

| Dấu hiệu | Cách xử lý |
|---|---|
| Thiếu Python | Cài Python 3.12 64 bit, rồi chạy lại. Câu lệnh Offline có thể đề nghị cài bằng winget. |
| Thiếu hoặc sai phiên bản thư viện | Kết nối Internet và nhấp đúp `INSTALL_REQUIREMENTS.bat`. |
| Thiếu dung lượng, giải nén lỗi hoặc checksum sai | Dọn chỗ trống hoặc chọn ổ khác, tải lại đúng ZIP, rồi giải nén toàn bộ. Dùng một thư mục ngắn như `D:\F0-Mentor` để tránh giới hạn đường dẫn của Windows. |
| Cổng localhost đang bận | Launcher thử cổng kế tiếp. Mở địa chỉ launcher in ra hoặc đóng phiên F0-Mentor cũ của chính bạn. |
| Chưa khai báo SSI hoặc còn giá trị mẫu | Chạy `CONFIGURE_SSI.bat`, điền đủ cặp cần dùng, lưu và mở lại `START_FULL.bat`. |
| SSI từ chối xác thực hoặc quyền DATA | Kiểm tra từng cặp khóa và quyền REST/WebSocket DATA do SSI cấp. Nhập lại khóa qua trình cấu hình và khởi động lại. |
| Ngoài giờ hoặc chưa có tick mới | Chờ phiên hợp lệ và mã phát sinh giao dịch. Xem giờ gốc của LAST_KNOWN hoặc giá EOD ở ô riêng. |
| Chưa có EOD mới | Xem lịch phiên, tình trạng SSI, trạng thái cập nhật và độ phủ. Chờ công bố rồi kiểm lại ngày. |

## Kiểm chứng tài chính

Trong **cả hai ZIP**, nhấp đúp `RUN_VERIFICATION.bat`. Kết quả kỳ vọng **25 PASS, 0 FAIL**. Tệp `Verification-Results/CALCULATION_VALIDATION.csv` cho biết giá trị kỳ vọng, giá trị tính được và sai số từng ca. Bộ kiểm chứng đo việc tính đúng công thức trên mẫu xác định trước. [Bộ kiểm chứng tải riêng](https://github.com/quangtruong229/F0-Mentor-Academic/releases/download/academic-one-command-2026-12-01-v2/F0-Mentor-Synthetic-Verification.zip)

Kiểm chứng lịch sử của đồ án tái tính Tổng quan tại ba phiên đối chiếu và kiểm 132 trường trên lịch sử cắt tại ngày đánh giá. Phân loại xu hướng được đối chiếu với một quy tắc đơn giản trên mẫu, với 12/15 trường hợp trùng nhãn. Nghiên cứu giá trị thông tin đo mối liên hệ mô tả ở 5, 10 và 20 phiên. Kết quả phụ thuộc giai đoạn và độ phủ, chưa xác nhận độ chính xác dự báo hay khả năng sinh lời.

## Giới hạn và nghiệm thu bản nộp

Sản phẩm tập trung vào phân tích kỹ thuật. Phân tích cơ bản nằm ngoài phạm vi vì chưa xác nhận được nguồn báo cáo tài chính có độ phủ đủ trong các API SSI FastConnect đã khảo sát. Dữ liệu lịch sử có phiên và mã thiếu quan sát. Cơ sở giá SSI Summary có phần chưa xác minh, nên giá khớp trong phiên hiển thị riêng với giá đóng cửa EOD. Academic Offline giữ dữ liệu tại ngày chốt. AI Mentor giải thích số liệu và cơ sở tri thức để người dùng tự ra quyết định.

- **WebSocket DATA theo yêu cầu.** Đã đối chiếu sổ tick cục bộ và các lượt xác thực, lưu tick. Chủ dự án quan sát FPT ở trạng thái **LAST_KNOWN**, giá **45.450 đồng** lúc **11:20:00.752 ICT ngày 01/12/2026**. Phiên EOD trên bản kiểm vẫn là **30/11/2026**. Bằng chứng này xác nhận tick đã được lưu và hiển thị, chưa ghi nhận badge LIVE trên trình duyệt.
- **REST DATA và EOD.** Chủ dự án đã cấp quyền và thấy app tiếp nhận yêu cầu. Chưa có bằng chứng cục bộ cho truy vấn REST thành công hoặc công bố phiên mới trong lượt nghiệm thu Full Connected này.
- **Scheduler Full Connected.** Là tùy chọn. Máy đối chiếu chưa đăng ký task Full Connected, nên lượt chạy theo lịch chưa được nghiệm thu.

### Phiên bản và SHA-256

[Academic Offline Release](https://github.com/quangtruong229/F0-Mentor-Academic/releases/tag/academic-one-command-2026-12-01-v2) ·
[SHA-256 Offline](https://github.com/quangtruong229/F0-Mentor-Academic/releases/download/academic-one-command-2026-12-01-v2/SHA256SUMS.txt) ·
[Full Connected v2 Release](https://github.com/quangtruong229/F0-Mentor-Academic/releases/tag/full-connected-2026-12-01-v2) ·
[SHA-256 Full Connected](https://github.com/quangtruong229/F0-Mentor-Academic/releases/download/full-connected-2026-12-01-v2/SHA256SUMS-Full-Connected.txt)
