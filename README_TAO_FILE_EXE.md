# Tạo bộ cài ToolBid_Setup.exe

Bộ cài `CaiDat_ToolBid.bat` dùng được ngay nhưng cần Internet để tải Python và Playwright trên máy khách. Muốn có **một file `.exe` duy nhất** (khách bấm Next → Next → Finish, không cần Internet để cài), đóng gói bằng GitHub Actions (miễn phí):

1. Tạo repo **riêng tư** trên GitHub, đẩy nguyên thư mục `ToolBid` lên (có cả thư mục `.github`).
2. Vào tab **Actions** → chọn **Build Tool Bid** → **Run workflow**.
3. Khoảng 5–8 phút sau, mở lần chạy vừa xong → mục **Artifacts** → tải `ToolBid_Setup` (bên trong là `ToolBid_Setup_1.0.0.exe`).

Bộ cài .exe:
- Cài vào `%LOCALAPPDATA%\Programs\ToolBid`, không cần quyền quản trị.
- Tạo lối tắt Tool Bid, Tool Bid – chạy thử, Gỡ bỏ trong menu Start và ngoài màn hình.
- Vẫn dùng Google Chrome có sẵn trên máy khách để mở muasamcong.

Nên ký số mã (code signing) cho file .exe trước khi phát cho khách, nếu không Windows SmartScreen sẽ cảnh báo "Windows protected your PC".

## Cấu trúc

| Đường dẫn | Nội dung |
|---|---|
| `app/toolbid_app.py` | Lõi phần mềm: máy chủ giao diện nội bộ (127.0.0.1), điều khiển cửa sổ Chrome, bot, lịch sử, cảnh báo Telegram |
| `app/engine.py` | Quy luật chào giá (đã có kiểm thử) |
| `app/bot.py` | Đọc màn hình tab Chào giá theo nhãn chữ, thao tác gõ giá → Enter → Chào giá → Đóng |
| `app/ui/index.html` | Giao diện 4 màn hình: Cài đặt, Chuẩn bị phiên, Bot đang chạy, Lịch sử |
| `app/mock_muasamcong.html`, `app/chay_thu.pyw` | Trang giả lập và chế độ chạy thử |
| `cai_dat.ps1`, `CaiDat_ToolBid.bat`, `go_bo.ps1` | Bộ cài nhanh không cần build |
| `build/installer.iss`, `.github/workflows/build-windows.yml` | Đóng gói .exe |

Dữ liệu người dùng: `%APPDATA%\ToolBid` (cai_dat.json, lich_su.json, nhat_ky\*.csv, chrome-profile).

## Chưa có trong bản 1.0
- Gói chia nhiều lô.
- Kiểm tra mã bản quyền với máy chủ (ô mã bản quyền hiện chỉ lưu lại, chưa xác thực).
- Cảnh báo qua Zalo (cần đăng ký Zalo OA), hiện dùng Telegram.
- Chưa chạy trên muasamcong thật: phiên đầu dùng chế độ Đề xuất.
