# F0-Mentor Full Connected trên Windows

Gói chạy giao diện Personal trên máy của bạn. Snapshot đến 30/11/2026 chứa 412 mã, 545.387 nến, 1.451 phiên Tổng quan và 510 tick SSI đã lưu. Có thể dùng Dashboard, Mentor offline và Replay trước khi cấu hình SSI.

## Tải, cài và khai báo SSI

1. Tải và giải nén toàn bộ ZIP. Cài Python 3.12 64 bit nếu cần. Lần đầu cần Internet để cài thư viện. Dự trù 3 GiB trống.
2. Nhấp đúp `CONFIGURE_SSI.bat`. Notepad mở đúng tệp. Thay các giá trị mẫu bằng khóa của bạn rồi nhấn **Ctrl+S**.
3. Nhấp đúp `START_FULL.bat`. Nếu chưa có API, bỏ qua bước 2 và dùng Dashboard, Mentor offline và Replay.

Trình cấu hình dùng `%LOCALAPPDATA%\F0-Mentor-Full-Connected\config\.env`, bên ngoài source. Nếu chỉ có `.env.txt` trong thư mục này, trình cấu hình sao chép sang tên đúng và giữ file gốc. Nếu đã có `.env`, trình cấu hình mở file đó và giữ nguyên nội dung. Nếu khóa được lưu ở chỗ khác, mở file cũ trên máy và chuyển bốn trường vào Notepad đang mở. Giữ khóa ngoài source, ZIP, ảnh và chat.

```dotenv
SSI_API_KEY=YOUR_REST_CONSUMER_ID
SSI_API_SECRET=YOUR_REST_CONSUMER_SECRET
SSI_WS_API_KEY=YOUR_WS_CONSUMER_ID
SSI_WS_API_SECRET=YOUR_WS_CONSUMER_SECRET
F0_EOD_LIVE_APPROVED=0
```

Điền cặp ConsumerID/ConsumerSecret cho REST DATA và cặp riêng cho WebSocket DATA. Nếu vừa sửa tệp, đóng và mở lại `START_FULL.bat`. `external_env_loaded` xác nhận đã đọc file, các cờ `*_credentials_configured` xác nhận đã điền đủ cặp khóa. SSI xác thực khi bạn gửi yêu cầu.

Trong **Phân tích cổ phiếu → Giá trong phiên và nguồn**, app nêu lý do khi chưa có cấu hình, ngoài phiên hoặc SSI từ chối xác thực. Trong phiên HOSE hợp lệ, chọn mã và nhấn **Cập nhật giá**. LIVE yêu cầu tick thật mới nhận, đúng mã và đạt kiểm định. LAST_KNOWN giữ thời điểm gốc và Replay phát lại tick đã lưu.

Sau **16:00 ICT** trong ngày giao dịch đã xác minh, đặt `F0_EOD_LIVE_APPROVED=1`, mở lại app rồi chọn **Yêu cầu cập nhật EOD**. Dùng `0` và mở lại app để thu hồi quyền thủ công. App chỉ công bố khi đạt điều kiện dữ liệu. Lịch trong gói đã được xác minh cho **năm 2026**.

[SSI FastConnect V3 · Market Data](https://developers.ssi.com.vn/en/docs/faq/market-data) · [SSI WebSocket](https://developers.ssi.com.vn/en/docs/api-reference/connectWebSocket)

## Chạy từ PowerShell

```powershell
Set-Location -LiteralPath 'C:\F0-Mentor\F0-Mentor-Full-Connected'
.\INSTALL_REQUIREMENTS.bat --called
if ($LASTEXITCODE -ne 0) { throw 'Cài thư viện thất bại' }
Set-Location -LiteralPath '.\F0-Mentor-Final'
& .\.venv\Scripts\python.exe -B -m scripts.full_connected app
```

Đổi `app` thành `check` để kiểm seed, revision và trạng thái cấu hình, `eod` để gửi yêu cầu EOD thủ công khi đã cấp quyền, hoặc `live --symbols FPT,HPG` để nhận tick trong một lượt giới hạn trong phiên. Nhấn Ctrl+C để đóng app. Dùng `INSTALL_REQUIREMENTS.bat` để sửa thư viện. Dùng `RUN_VERIFICATION.bat` để chạy bộ kiểm chứng và đọc `Verification-Results\CALCULATION_VALIDATION.csv`.

## Lên lịch EOD tùy chọn

Từ thư mục `F0-Mentor-Final`, sau khi đã chạy app và khai báo REST DATA, mở PowerShell bằng tài khoản Windows vận hành. Lệnh dưới đây hỏi trước khi tạo task riêng `F0Mentor-Full-Connected-EOD`. Giờ chọn theo đồng hồ máy và phải tương ứng với sau 16:00 ICT. Giữ đăng nhập vào giờ task chạy. Thêm `-EnableMaintenance` nếu muốn task rà soát lại dữ liệu lịch sử. Các lần rà soát được ghi riêng và không tự sửa snapshot.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\topic14_routine_lane.ps1 -FullConnected -Action Register -LocalTime '17:15'
```

Dùng Task Scheduler để tắt task Full Connected. Quyền chạy theo lịch do người dùng tạo trong thư mục `config`. Full Connected lưu checkpoint, ledger, log và tick mới trong `%LOCALAPPDATA%\F0-Mentor-Full-Connected\runtime\stt14_final_v2`. Lịch sử EOD đã công bố đến 30/11 nằm trong snapshot nền. Thư mục `data-seed` trong ZIP chứa bộ dữ liệu khởi tạo được kiểm SHA-256.
