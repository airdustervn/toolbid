# Cài đặt bảo mật chống crack — việc cần làm MỘT LẦN

Từ bản 1.9.1, lõi `engine.py` (logic chào giá) được **mã hóa** thành `engine.enc`.
Khóa giải mã chỉ nằm trong giấy phép hợp lệ. Để build chạy được, cần cấu hình khóa.

## 1. Khóa engine (ENGINE_KEY) — BẮT BUỘC

Khóa đã được tạo sẵn và lưu trên máy chủ cấp phép (Supabase), bảng `app_config`,
dòng `engine_key`. **Cùng một giá trị đó** phải được đặt làm GitHub secret để build dùng khi mã hóa.

Các bước:
1. Mở Supabase → project `toolbid-license` → **Table editor** → bảng `app_config`
   → dòng `key = engine_key` → copy ô `value` (chuỗi 43 ký tự).
2. Mở GitHub repo `airdustervn/toolbid` → **Settings → Secrets and variables → Actions**
   → **New repository secret**:
   - Name: `ENGINE_KEY`
   - Secret: dán giá trị vừa copy.
3. Lưu lại. Từ giờ nút **Run workflow** sẽ build được bản mã hóa engine.

> Khóa này là bí mật: không đưa vào git, không gửi qua chat. Chỉ nằm ở 2 nơi trên.
> Muốn đổi khóa (khi nghi lộ): đổi `engine_key` trong app_config + đổi secret ENGINE_KEY
> cùng một giá trị mới, rồi build lại và phát hành; người dùng mở app sẽ tự lấy khóa mới.

## 2. Che mã PyArmor — tùy chọn

Khi **Run workflow**, bật ô **"Che mã bằng PyArmor (chống dịch ngược)"** để làm rối bytecode.
Không cần cấu hình gì thêm.

## 3. Ký số .exe — tùy chọn (khuyến nghị khi bán rộng)

Cần mua chứng chỉ ký mã (code signing certificate, dạng file .pfx). Rồi thêm 2 secret:
- `CODE_SIGN_PFX_BASE64`: nội dung file .pfx mã hóa base64
  (`certutil -encode cert.pfx cert.txt` rồi bỏ 2 dòng đầu/cuối, hoặc PowerShell
  `[Convert]::ToBase64String([IO.File]::ReadAllBytes("cert.pfx"))`).
- `CODE_SIGN_PASSWORD`: mật khẩu file .pfx.

Có đủ 2 secret thì build tự ký `ToolBid.exe` và bộ cài. Thiếu thì bỏ qua êm (vẫn build bình thường).

## Vì sao cách này chặn được crack

- `engine.enc` dùng AES-256-GCM: sửa 1 byte là giải mã thất bại (tự phát hiện giả mạo).
- Khóa KHÔNG nằm trong .exe. Kẻ crack vá chỗ kiểm tra bản quyền cũng vô ích vì
  không có khóa thì không giải mã được engine → không có logic để chạy.
- PyArmor + ký số làm phần còn lại khó dịch ngược và khó sửa.
