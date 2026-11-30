# F0-Mentor · STT 14

## GIẢNG VIÊN — TẢI VÀ TRẢI NGHIỆM SẢN PHẨM

F0-Mentor là đồ án STT 14 giúp đọc dữ liệu và giải thích trạng thái kỹ thuật cùng phiên. Giảng viên có thể tải bản Academic Full trực tiếp và chạy trên Windows.

1. Cài **Python 3.12**.
2. Tải [**F0-Mentor-Complete-Submission.zip**](https://github.com/quangtruong229/F0-Mentor-Academic/releases/download/academic-complete-2026-11-30-v1/F0-Mentor-Complete-Submission.zip).
3. Giải nén toàn bộ ZIP một lần và giữ nguyên các thư mục cạnh hai tệp BAT.
4. Nhấp đúp **START_ACADEMIC.bat**. Trình duyệt sẽ mở Dashboard cục bộ.
5. Trải nghiệm bốn tab. Thử Tổng quan ngày **19/11/2026**, chọn **FPT** hoặc **HPG** để xem Replay, so sánh cùng phiên và đặt câu hỏi cho AI Mentor.
6. Nhấp đúp **RUN_VERIFICATION.bat** để kiểm chứng công thức. Kết quả nằm trong **Verification-Results/CALCULATION_VALIDATION.csv**.

Internet cần để tải ZIP và cài dependencies lần đầu. Sau khi cài, ứng dụng và bộ kiểm chứng chạy offline. Giảng viên không cần đăng nhập GitHub, SSI API key, Terminal, VS Code hoặc Streamlit Community Cloud. Dừng ứng dụng bằng **Ctrl+C** trong cửa sổ chạy, rồi mở lại **START_ACADEMIC.bat** khi cần.

Snapshot chốt ngày **30/11/2026**. LAST_KNOWN hiển thị giá giao dịch đã lưu cho mã có tick. Replay giữ timestamp gốc và mang nhãn REPLAY. Các mã chưa có tick dùng giá đóng cửa EOD nếu có; nhãn của giá vẫn là EOD. SSI Summary chưa xác minh cơ sở giá thực thi. AI Mentor giải thích dữ liệu trong snapshot và không đưa khuyến nghị mua/bán.

[Xem các ZIP thành phần và SHA-256](https://github.com/quangtruong229/F0-Mentor-Academic/releases/tag/academic-complete-2026-11-30-v1)

### Bốn chức năng chính

| Màn hình | Gợi ý trải nghiệm |
|---|---|
| Tổng quan thị trường | Chọn ngày 19/11/2026 để xem tổng quan tái dựng, thử ba mức độ nhạy và rê chuột trên tám KPI. Ngày 01/02/2021 cho thấy giới hạn warm-up. |
| Phân tích cổ phiếu | Chọn FPT hoặc HPG. Ở ngày mới nhất, LAST_KNOWN là tick SSI lưu gần nhất, ghi ngày, giờ và nguồn. Mở Phát lại tick, chọn một phiên của FPT/HPG. Replay thực có nhãn REPLAY. Với mã thiếu tick, xem giá đóng cửa phiên gần nhất nếu có. |
| So sánh cổ phiếu | Chọn FPT và thêm HPG hoặc ACB để đối chiếu cùng phiên. |
| AI Mentor | Hỏi “Xu hướng cổ phiếu đang chọn là gì?” hoặc “RSI và MACD của FPT ở phiên này khác nhau thế nào?”. Mentor giải thích bằng bằng chứng hiện có và không đưa khuyến nghị mua/bán. |

**Historical Coverage.** Màn hình ghi ngày snapshot và ngày đánh giá. Kết quả nền tái dựng từ quan sát đến ngày đã chọn, tách khỏi phiên EOD đã công bố. Khoảng thiếu được giữ nguyên. Mỗi chỉ báo dùng mẫu đủ điều kiện riêng. SSI Summary chưa xác minh cơ sở giá thực thi; ABT có cảnh báo riêng cho bản ghi hiệu chỉnh. Thống kê ở mục **Phương pháp và kiểm chứng** mô tả mẫu nghiên cứu.

**Các chế độ.** Academic Full Offline dùng snapshot và tick đã lưu, không cần tài khoản dịch vụ hoặc credentials khi chạy. Academic Synthetic dùng dữ liệu mô phỏng tách riêng. Academic Online yêu cầu đăng nhập được cấp quyền và nghiệm thu hạ tầng. Personal dùng dữ liệu vận hành riêng của chủ dự án.




F0-Mentor hỗ trợ nhà đầu tư mới đọc trạng thái kỹ thuật trung hạn và hiểu giới hạn của bằng chứng. Ứng dụng có bốn tab gồm Tổng quan thị trường, Phân tích cổ phiếu, So sánh cổ phiếu cùng phiên và AI Mentor. Mentor giải thích bằng chứng, chỉ báo và khái niệm tài chính. Quyết định giao dịch thuộc về người dùng.

Giao diện Streamlit và biểu đồ Plotly dùng chung Financial Engine V4.1, bộ kiểm định dữ liệu và cơ sở kiến thức V1.2. Ở chế độ Personal, SSI FastConnect V3 DATA cung cấp dữ liệu qua pipeline staging, kiểm định và công bố EOD. Luồng giá trong phiên có trạng thái và thời điểm riêng.

## Chạy Academic

Môi trường tham chiếu là Python 3.12. Từ thư mục dự án trên Windows, chạy PowerShell.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B -m data_acquisition_v4.topic14_launcher app
```

Mở http://127.0.0.1:8501. Có thể truyền `--port 8502` nếu cổng mặc định đang dùng. Trên macOS/Linux, tạo môi trường bằng `python3.12 -m venv .venv` và thay đường dẫn Python bằng `.venv/bin/python` trong các lệnh chạy ứng dụng.

Academic tạo dữ liệu mô phỏng trong thư mục tạm và chạy Mentor ngoại tuyến. Thử QXA để xem dữ liệu đầy đủ và QXE để xem cảnh báo quan sát trễ. Chế độ này chạy độc lập với SSI, Gemini, tài khoản và workspace phát triển.

## Chạy Personal

Chỉ cấu hình chế độ này khi có quyền đọc dữ liệu SSI. Đặt `F0_MENTOR_DATA_ROOT` thành đường dẫn tuyệt đối đến thư mục dữ liệu vận hành bên ngoài source, chứa snapshot, manifest và các thư mục revision đã chuẩn bị. Gói này cần data root có sẵn để chạy Personal và chỉ kèm bộ sinh dữ liệu mô phỏng cho Academic. Thiết lập biến đường dẫn trước khi mở Python. Xem `.env.example` cho tên biến. Chạy mặc định ở chế độ chỉ đọc.

```powershell
$env:F0_MENTOR_DATA_ROOT = 'X:\du-lieu-van-hanh\hose'
.\.venv\Scripts\python.exe -B -m data_acquisition_v4.topic14_launcher app --mode personal
```

Để dùng tích hợp SSI khi được phê duyệt, đặt `F0_MENTOR_ENABLE_OPERATIONS=1` và cấu hình credentials qua biến môi trường hoặc file tuyệt đối `F0_MENTOR_ENV_FILE` bên ngoài source. EOD vẫn cần phê duyệt riêng và sử dụng khóa worker cùng checkpoint hiện hữu. Giữ một tác vụ Scheduled EOD cho mỗi bộ dữ liệu. Luồng giá chỉ mở khi người dùng yêu cầu và cổng phiên cho phép. Gemini là tùy chọn Personal, cần cài riêng `google-genai`, xác minh Free Tier và giữ `AI_EXTERNAL_DATA_ALLOWED=false`. Đặt `F0_MENTOR_MENTOR_STATE` trước khi khởi chạy nếu cần tiếp tục dùng ledger đã có.

## Dữ liệu và kiến thức

Kết luận mô tả quan sát hợp lệ, thời điểm, chất lượng và cơ sở giá được ghi nhận. Khoảng trống và dữ liệu trễ có thể giới hạn nhận định. Giá lưu trong phiên và nến EOD có mục đích và điều kiện sử dụng riêng. Mentor có thể trả lời ngoại tuyến khi thiếu quyền hoặc dịch vụ ngoài không khả dụng.

Cơ sở kiến thức đi kèm là nội dung do dự án biên soạn. Catalog trong gói dẫn ba nguồn nội bộ gồm Financial Engine và quy ước chỉ báo, hợp đồng dữ liệu SSI của dự án, và ghi chú biên tập. Các record trong gói dẫn các nguồn nội bộ này. Tài liệu tham khảo bên ngoài, kể cả sách Steven B. Achelis và bộ bài giảng Phân tích chứng khoán, cần được xác minh nguồn và quyền trước khi dẫn như tài liệu đã sử dụng. Công thức và cửa sổ quan sát thực tế được định nghĩa trong Financial Engine. Quyền phân phối dữ liệu SSI và tài liệu bên thứ ba được xét riêng.

Lịch kiểm phiên EOD hiện có phạm vi năm 2026. Vận hành năm tiếp theo cần lịch giao dịch chính thức được kiểm chứng và được kiểm thử trước khi bật thu thập cho năm đó.

## Streamlit Community Cloud

Academic Online là chế độ riêng, dùng entrypoint streamlit_academic_online.py, OIDC và quyền truy cập do chủ dự án quản lý. Lưu mọi cấu hình bí mật tại máy chủ. Quy trình tải và chạy Academic Full ở đầu README dùng bản offline đã bàn giao.

Kiểm thử Academic trực tiếp bằng `python -m streamlit run streamlit_academic.py`. Entrypoint này luôn chạy Academic trong tiến trình riêng, dùng fixture tạm dùng chung giữa các session và giữ các thiết lập giao diện riêng theo session. Lệnh Personal tiếp tục dùng launcher ở trên.

[Hướng dẫn deploy của Streamlit](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)

## Academic Full Offline

Dùng bản dữ liệu riêng đã được cấp quyền. Giải nén Data Pack ngoài source. Giữ hai file
`academic_full.sqlite3` và `manifest.json` trong cùng thư mục. Kiểm SHA-256 trước khi chạy.

```powershell
$env:F0_MENTOR_FULL_PACK = 'D:\du-lieu-rieng\F0-Mentor-Academic-Full-Data'
.\.venv\Scripts\python.exe -B -m streamlit run streamlit_academic_full.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

Trên Linux/macOS, đặt biến bằng `export F0_MENTOR_FULL_PACK=/path/to/pack` và dùng Python trong venv.
Academic Full đọc lịch sử SSI đã công bố từ snapshot, hiển thị cutoff và cảnh báo cơ sở giá.
Mentor chạy offline. Gói mở rộng có tick giao dịch SSI đã lưu cho các mã được ghi trong manifest.
Giá lưu gần nhất có nhãn LAST_KNOWN. Mã thiếu tick hiển thị UNAVAILABLE và giá EOD ở khu vực riêng.
Replay cho phép chọn một phiên dữ liệu thật hoặc QX-REPLAY mô phỏng. Giữ Data Pack ngoài Git.

Không cần Data Pack khi chạy Academic Synthetic bằng launcher mặc định hoặc
`streamlit_academic.py`. Academic Full dùng `streamlit_academic_full.py` cố định,
không nhận cấu hình Personal từ query parameter.

## Academic Online riêng tư

Entrypoint là streamlit_academic_online.py. Cấu hình OIDC và F0_MENTOR_ONLINE_GRANTS tới file quyền JSON ngoài source.
Dùng các vai trò OWNER, LECTURER hoặc LECTURER_LIVE theo cặp issuer/subject. Gắn Data Pack đã xác minh tại F0_MENTOR_FULL_PACK.
Realtime SSI DATA theo yêu cầu dùng một worker riêng trên host Linux hoặc Windows, mặc định tắt. Xem Online Runbook đi kèm để cấu hình.

Personal có thể trỏ F0_MENTOR_HISTORY_CACHE đến Academic Full Data Pack đã xác minh để đọc tổng quan lịch sử nhanh hơn. Cache chỉ được dùng khi revision và SHA-256 của snapshot nền trùng khớp.
