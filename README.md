# F0-Mentor Academic Full

| Phiên bản | Dùng khi | Tải trực tiếp |
|---|---|---|
| **Academic Offline** | Xem và chấm đồ án ngay với snapshot, Mentor offline, giá đã lưu và Replay. | [Complete Submission ZIP](https://github.com/quangtruong229/F0-Mentor-Academic/releases/download/academic-one-command-2026-12-01-v2/F0-Mentor-Complete-Submission.zip) |
| **Full Connected** | Chạy Personal tại máy bạn. Dùng khóa SSI FastConnect DATA riêng cho giá trong phiên, cập nhật EOD và lịch tùy chọn. | [Full Connected ZIP](https://github.com/quangtruong229/F0-Mentor-Academic/releases/download/full-connected-2026-12-01-v1/F0-Mentor-Full-Connected.zip) |

## Phiên bản 1 · Academic Offline

**[⬇ Tải bộ F0-Mentor đầy đủ cho Windows · Complete Submission ZIP](https://github.com/quangtruong229/F0-Mentor-Academic/releases/download/academic-one-command-2026-12-01-v2/F0-Mentor-Complete-Submission.zip)**

Đây là gói chính, gồm mã nguồn, dữ liệu Academic và bộ kiểm chứng. Nhấp liên kết trên để tải trực tiếp ngay từ trang này.

1. Cài **Python 3.12** nếu máy chưa có.
2. Giải nén toàn bộ ZIP, rồi nhấp đúp **`START_ACADEMIC.bat`**.
3. Chờ trình duyệt tự mở. Lần đầu cần Internet để cài thư viện. Sau khi cài xong, có thể chạy offline.

## Khởi chạy F0-Mentor chỉ với một câu lệnh PowerShell

**Bước 1.** Mở Windows PowerShell.

**Bước 2.** Sao chép và chạy câu lệnh sau. Nếu máy thiếu Python 3.12, bộ cài hỏi bạn trước khi dùng winget.

```powershell
& { $ErrorActionPreference='Stop'; $root=Join-Path $env:LOCALAPPDATA 'F0-Mentor-Academic'; [IO.Directory]::CreateDirectory($root) | Out-Null; $script=Join-Path $root 'bootstrap-0d9a2e781d7d.ps1'; $sha='0d9a2e781d7d0911f5bec4fc236ee9baed466c1465367a731b56e504618de869'; if (!(Test-Path -LiteralPath $script -PathType Leaf)) { $part="$script.$([guid]::NewGuid().ToString('N')).part"; try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 45 -Uri 'https://github.com/quangtruong229/F0-Mentor-Academic/releases/download/academic-one-command-2026-12-01-v2/bootstrap_academic.ps1' -OutFile $part; if ((Get-FileHash -LiteralPath $part -Algorithm SHA256).Hash -ine $sha) { throw 'Bootstrap SHA-256 mismatch.' }; [IO.File]::Move($part,$script) } finally { if (Test-Path -LiteralPath $part -PathType Leaf) { Remove-Item -LiteralPath $part -Force } } }; if ((Get-FileHash -LiteralPath $script -Algorithm SHA256).Hash -ine $sha) { throw 'Cached bootstrap SHA-256 mismatch. Rename the cached script and rerun.' }; Unblock-File -LiteralPath $script; & powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File $script; if ($LASTEXITCODE -ne 0) { throw 'F0-Mentor setup did not complete. See the message above.' } }
```

**Bước 3.** Chờ ứng dụng tự mở trên trình duyệt. Giữ cửa sổ PowerShell mở trong khi sử dụng. Nhấn **Ctrl+C** để dừng ứng dụng.

## Phiên bản 2 · Full Connected

1. [Tải Full Connected ZIP](https://github.com/quangtruong229/F0-Mentor-Academic/releases/download/full-connected-2026-12-01-v1/F0-Mentor-Full-Connected.zip), giải nén toàn bộ và cài Python 3.12 nếu cần.
2. Nhấp đúp `START_FULL.bat` để tạo môi trường và dữ liệu riêng. Dashboard, Mentor offline và Replay chạy được ngay với snapshot đến **30/11/2026**.
3. Sao chép `.env.example` từ gốc gói vào `%LOCALAPPDATA%\F0-Mentor-Full-Connected\config`, đổi tên bản sao thành `.env` rồi điền các cặp SSI REST DATA và WebSocket DATA.
4. Mở lại `START_FULL.bat` và xem trạng thái đã đọc cấu hình. Trong phiên hợp lệ, chọn mã rồi nhấn **Cập nhật giá**. Để yêu cầu EOD sau 16:00 ICT, cấp quyền trong tệp `.env` riêng rồi chọn **Yêu cầu cập nhật EOD**.
5. Nếu thiếu thư viện, chạy `INSTALL_REQUIREMENTS.bat`. Khi SSI từ chối kết nối, kiểm tra cặp khóa, quyền DATA và lịch HOSE. Nguồn lịch trong bản này đã xác minh năm 2026.

[Hướng dẫn cấu hình SSI, chạy thủ công và lên lịch tùy chọn](delivery/windows/FULL_CONNECTED.md)

## F0-Mentor dành cho ai?

Đồ án STT 14 giúp nhà đầu tư cá nhân mới đọc và hiểu trạng thái kỹ thuật cùng phiên. Academic Full có bốn tab **Tổng quan thị trường**, **Phân tích cổ phiếu**, **So sánh cổ phiếu cùng phiên** và **AI Mentor**. Thử Tổng quan ngày 19/11/2026, đổi mức độ nhạy, xem tooltip và chọn FPT hoặc HPG để trải nghiệm Replay.

## Yêu cầu Windows

- Windows 64 bit, Windows PowerShell và Python **3.12**. Dùng winget khi được hỗ trợ hoặc cài Python 3.12 từ python.org rồi chạy lại cùng câu lệnh.
- Dự trù **2 GiB** trống cho lần cài đầu, gồm tải, giải nén và cài thư viện. Bản cài mẫu gồm snapshot và venv chiếm khoảng **0,64 GiB** theo số đo trên máy Windows kiểm thử.
- Internet cần để tải gói và cài hoặc sửa thư viện. Khi gói và thư viện đã đủ, Academic chạy offline. GitHub login, SSI API key, OAuth, Git, VS Code và Streamlit Community Cloud không cần cho Academic Offline.

## Mở lại và sửa thư viện

App dùng cổng localhost 8502 nếu trống và tự tìm cổng khác nếu cần.

1. Nhấp đúp **START_ACADEMIC.bat** trong thư mục đã giải nén hoặc chạy lại câu lệnh ở trên. Bộ cài tự tái sử dụng bản đúng checksum. Bản cài bằng PowerShell nằm dưới **%LOCALAPPDATA%\F0-Mentor-Academic**.
2. Nếu thư viện thiếu, sai phiên bản hoặc không import được, nhấp đúp **INSTALL_REQUIREMENTS.bat**. Kết nối Internet nếu bộ cài cần tải gói. Bộ cài dùng phiên bản trong requirements.txt và kiểm lại bằng pip check và import smoke test.

## Kiểm chứng tài chính

Nhấp đúp **RUN_VERIFICATION.bat** để chạy Synthetic Verification bằng cùng .venv. Bộ kiểm chứng tính số ca PASS/FAIL từ kết quả thực tế và lưu báo cáo **Verification-Results/CALCULATION_VALIDATION.csv**.

## Giới hạn dữ liệu

Academic Full sử dụng snapshot **30/11/2026** gồm **412 mã, 545.387 nến, 1.451 phiên Market Overview**. Ngày thiếu warm-up và các chỉ tiêu thiếu mẫu được chú thích. LAST_KNOWN hiển thị giá giao dịch đã lưu của FPT/HPG với thời điểm gốc. Replay có nhãn riêng; mã chưa có tick dùng giá đóng cửa EOD nếu có. SSI Summary có giới hạn cơ sở giá. Bản Offline không tải giá mới và không phát lệnh; Mentor giải thích bằng chứng và không khuyến nghị mua/bán.

Academic Synthetic dùng dữ liệu mô phỏng. Academic Online và Personal là các chế độ riêng có quyền truy cập và cấu hình riêng. Gemini tùy chọn trong Personal không nằm trong bộ cài Academic.

[Release và các ZIP thành phần](https://github.com/quangtruong229/F0-Mentor-Academic/releases/tag/academic-one-command-2026-12-01-v2) · [SHA-256](https://github.com/quangtruong229/F0-Mentor-Academic/releases/download/academic-one-command-2026-12-01-v2/SHA256SUMS.txt)
