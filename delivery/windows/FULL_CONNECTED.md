# F0-Mentor Full Connected trên Windows

Gói chạy giao diện Personal trên máy của bạn. Snapshot đến 30/11/2026 chứa 412 mã, 545.387 nến, 1.451 phiên Tổng quan và 510 tick SSI đã lưu. Có thể dùng Dashboard, Mentor offline và Replay trước khi cấu hình SSI.

## Tải, cài và khai báo SSI

1. Cài Python 3.12 64 bit. Lần đầu cần Internet để cài thư viện. Dự trù tối thiểu 3 GiB trống.
2. Giải nén toàn bộ, ví dụ vào `C:\F0-Mentor\F0-Mentor-Full-Connected`. Nhấp đúp `START_FULL.bat` để cài thư viện, khởi tạo dữ liệu và mở Dashboard.
3. Trong File Explorer, mở `%LOCALAPPDATA%\F0-Mentor-Full-Connected\config`. Sao chép `.env.example` từ gốc gói vào đó và đổi tên bản sao thành `.env`. Bật hiển thị phần mở rộng để tránh lưu thành `.env.txt`.
4. Điền ConsumerID/ConsumerSecret cho **SSI REST DATA** vào `SSI_API_KEY` / `SSI_API_SECRET`. Điền cặp **WebSocket DATA** vào `SSI_WS_API_KEY` / `SSI_WS_API_SECRET`. Khi khai báo cả hai nhóm, runtime hiện yêu cầu ConsumerID WebSocket khác ConsumerID REST. Sản phẩm sử dụng quyền DATA và không sử dụng Trading API.
5. Mở lại `START_FULL.bat`. Các cờ `external_env_loaded`, `rest_credentials_configured`, `websocket_credentials_configured` báo cấu hình đã đọc và đủ trường. Xác thực với SSI chỉ diễn ra khi bạn gửi yêu cầu. Nếu SSI từ chối, kiểm tra cặp khóa, quyền DATA của từng nhóm, hạn mức và cửa sổ phiên. Giữ khóa ngoài source, ZIP, ảnh và chat.
6. Trong phiên HOSE đã xác minh, chọn mã và nhấn **Cập nhật giá**. LIVE đòi hỏi tick thật vừa nhận, đúng mã và đủ kiểm định. LAST_KNOWN giữ thời điểm gốc, UNAVAILABLE báo khi chưa có tick và Replay phát lại tick đã lưu. Giá đóng cửa EOD hiển thị riêng.
7. Sau **16:00 ICT** trong phiên đã xác minh, đặt `F0_EOD_LIVE_APPROVED=1` trong `.env`, mở lại app rồi chọn **Yêu cầu cập nhật EOD**. Sau lượt chạy, kiểm trạng thái EOD. Dùng `0` và mở lại app để thu hồi quyền thủ công. Với ngày thiếu dữ liệu, app chờ đến khi đủ điều kiện công bố. Lịch hiện xác minh **năm 2026**. Năm khác cần lịch đã xác minh trước khi tác vụ theo phiên hoạt động.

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
