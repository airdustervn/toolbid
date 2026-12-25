# Tool Bid – bàn giao để làm tiếp (cập nhật 14/12/2026, bản 1.5.0)

## Tool Bid là gì
Phần mềm Windows cho nhà thầu: theo dõi phiên **chào giá trực tuyến rút gọn** trên muasamcong và **tự chào giá** theo quy luật (giá sàn, giảm k bước, chạy suốt phiên / X phút cuối, chốt cuối, chế độ Đề xuất). Bán theo **mã bản quyền**.

## Trạng thái hiện tại – bản 1.4.0
| Phần | Tình trạng |
|---|---|
| Phần mềm (giao diện 4 màn hình, bot, lịch sử, Telegram) | Xong, đã chạy trọn phiên trên trang giả lập |
| Đọc màn hình muasamcong | Theo bố cục video hướng dẫn chính thức (nhãn chữ: Thời gian còn lại, Giá thấp nhất hiện tại, Giá trần, Bước giá, Giá của bạn hiện tại, Hạng; thao tác gõ giá → Enter → Chào giá → Đóng). **Chưa chạy trên muasamcong thật** |
| Bản quyền (kích hoạt, 7 ngày offline, khóa/gia hạn/gỡ máy) | Xong, máy chủ thật đã kiểm thử đủ trường hợp |
| Trang quản trị bản quyền | Xong (`admin/QuanTri_BanQuyen_ToolBid.html`) |
| Phân tích giá Excel (giá thấp nhất còn lãi) | Xong (bản 1.2.0). File mẫu `app/ui/mau_phan_tich_gia.xlsx`; công thức trong `app/phan_tich_gia.py`. Mặc định bắt buộc có file trước khi bật bot; bot không bao giờ chào dưới giá còn lãi; chặn khi giá trần không có lãi hoặc file của gói khác. Đã kiểm thử 5 trường hợp trên trang giả lập |
| Chế độ Chốt giây cuối | Xong (bản 1.3.0), là mặc định. Lý do: phiên thật 14/12/2026 cả 3 người đứng đầu đều chào trong 7 giây cuối, người thắng ở 59,45 giây; kiểu phản ứng mỗi lần bị vượt (~1 giây/lần) sẽ luôn thua. Cách chạy: im lặng suốt phiên; còn 10 giây thì điền sẵn giá chốt (= giá sàn hiệu lực gồm giá còn lãi, làm tròn lên theo bước giá) + Enter; bấm Chào giá khi còn (độ trễ ước tính + dư an toàn 1,5 giây); lỗi thì thử lại 1 lần. Giờ kết thúc ước lượng theo đồng hồ máy từ lúc đồng hồ trang nhảy số. Mã: `_nhip_chot` trong `toolbid_app.py`, `dien_gia`/`bam_chao` trong `bot.py`. Đã thử trên trang giả lập có đối thủ bắn ở 0,5–0,6 giây cuối (tham số `tre`, `ban_cuoi`, `san_b`): sàn thấp hơn đối thủ → thắng; cao hơn → hạng 2, không chào dưới sàn; độ trễ 0,8 giây vẫn kịp |
| Chốt giây cuối chính xác 0,x giây | Bản 1.4.0. (1) Đồng bộ giờ với máy chủ muasamcong (`app/dong_ho.py`): hỏi HEAD lấy header `Date`, canh từng lần hỏi đúng lúc máy chủ nhảy giây, giao các khoảng → sai số thường ±10–40 ms; đo lại khi còn 75 giây, dừng hỏi khi còn 8 giây. (2) Giờ đóng phiên: ưu tiên ô *Giờ đóng phiên* nhập tay hoặc dòng 'Thời điểm kết thúc/đóng…' trên trang (quy đổi theo giờ máy chủ); không có thì lấy đồng hồ trang (giao khoảng mỗi lần đọc) rồi làm tròn phút theo giờ máy chủ. Giờ nhập lệch đồng hồ trang quá −1,5/+1,2 giây thì bỏ qua. (3) Bấm: còn 10 giây điền sẵn + Enter, còn 4 giây kiểm tra lại ô giá, rồi chờ chính xác (ngủ + quay vòng ms cuối) và bấm bằng 1 cú click chuột vào toạ độ đã đo sẵn, để hệ thống nhận trước giờ đóng *Chốt: trước giờ đóng* giây (mặc định 0,5; đã trừ độ trễ mạng 1 chiều). (4) Không thấy 'chào giá thành công' sau max(0,3 s; 2×độ trễ + 0,2 s) thì bấm dự phòng (tối đa 3 lần) nếu còn kịp. (5) Chrome chạy với cờ tắt ru ngủ tab nền. Mã: `_gio_dong`, `_nhip_chot`, `_ban_chot` trong `toolbid_app.py`; `chuan_bi_bam`/`bam_nhanh` trong `bot.py`. Trang giả lập có thêm tham số `dong` (giờ đóng, ms), `skew` (giờ máy chủ lệch trình duyệt), `dh=may` (đồng hồ trang chạy theo giờ trình duyệt), `mat_lan_dau=1` (rớt lần bấm đầu). Đã thử: hệ thống nhận ở 0,50 / 0,44 / 0,41 / 0,26 / 0,25 giây trước giờ đóng với các mức lệch giờ +0,73 / −1,37 s, trễ 40–150 ms, có rớt lần bấm đầu |
| Nhiều gói, nhiều tài khoản cùng lúc | Bản 1.5.0 (`app/nhieu_goi.py`). Mỗi gói là một **phiên** = một tiến trình riêng (cổng 8800 + số phiên), nên giá sàn, đồng hồ, nhật ký không lẫn nhau; phiên 0 là Tool Bid mở bằng biểu tượng. Mỗi tài khoản một hồ sơ Chrome (`tai_khoan/<mã>/`, tài khoản đầu giữ chỗ cũ); các phiên cùng tài khoản gắn chung một Chrome, mỗi gói một tab. Danh sách ở `cac_phien.json`; cài đặt, bản quyền, lịch sử dùng chung, chỉ tính một máy. **Mỗi mã TBMT chỉ một tài khoản được chào, không có tùy chọn tắt**: khóa tệp `khoa/goi_<mã>.lock` khi bot chạy, `goi_tai_khoan.json` ghi tài khoản đã có giá chào (kể cả chào tay). Tab đổi sang gói khác giữa phiên thì bot tạm ngưng. Không đọc được mã TBMT thì chỉ chạy được một bot. Tối đa 12 phiên. Kiểm thử: `python build/thu_nhieu_goi.py` (trang giả lập). **Chưa chạy trên muasamcong thật**: chưa biết hệ thống có cho một tài khoản mở nhiều phiên chào giá cùng lúc không |
| Tự tìm và mở gói | Bản 1.6.0 (`app/mo_goi.py`). Nhập mã TBMT → tìm gói → bấm Chào giá ở thông báo mời thầu → vào tab Chào giá; tìm gói theo từ khóa, khu vực, giá trị. Nhớ địa chỉ phiên ở `goi_da_mo.json` để lần sau mở thẳng. Người dùng tự đăng nhập, giải captcha, ký số; không tự bật bot, không chạy khi bot đang chạy. Khi trang thật khác dự kiến, xem `nhat_ky/mo_goi.txt`. Thử: `python build/thu_mo_goi.py`. **Mới thử trên trang mẫu, chưa chạy trên muasamcong thật** |
| Tự mở gói khi chạy nhiều gói | Bản 1.7.0. "+ Thêm gói" nhận luôn mã TBMT. Chặn hai tài khoản cùng gói ngay ở bước mở (`NhieuGoi.duoc_mo`, `danh_dau_mo`: khóa `khoa/mo_<mã>_<tk>_<phiên>.lock`), không có tùy chọn tắt. Chỉ đi theo tab do chính tab của mình mở (sự kiện popup), không chuyển trang hay đóng tab có bot chạy. `goi_da_mo.json` lưu riêng từng tài khoản. Chế độ chạy thử nhận thêm trang ở `http://127.0.0.1:` để thử tự động. Thử: `build/thu_mo_nhieu_goi.py`; giá sàn theo từng gói trên giao diện: `build/thu_gia_san.py` |
| Phản ứng nhanh khi bị vượt | Bản 1.8.0, theo video phiên thật 25/12/2026 (IB2600633120). Đồng hồ "Thời gian còn lại" của muasamcong làm tròn XUỐNG: hiện 00 giây suốt giây cuối, nên `chup()` cộng thêm 1 giây và đếm tiếp; bản cũ nghỉ sớm 1 giây. Bot canh thay đổi trên trang (`cho_doi`) thay vì ngủ rồi đọc lại; `_dien_nhanh` điền giá và đo nút trong ít lượt nhất, không được thì tự quay về đường cũ `dien_gia`. Coi là chào xong khi "Giá của bạn hiện tại" đúng giá vừa chào hoặc hộp chúc mừng ghi đúng giá đó. Đo: `build/do_phan_ung.py` (đặt `APP=` để so với bản khác) |
| Tự tải lại khi muasamcong lỗi | Bản 1.9.0 (`_trang_hong`, `_phuc_hoi` trong `toolbid_app.py`, `phuc_hoi` trong `mo_goi.py`). Bot đang chạy mà không đọc được màn hình Chào giá quá 1,2 giây, đồng hồ đứng quá 6 giây, mất ô nhập giá quá 4 giây hoặc chào lỗi 2 lần liên tiếp thì tự tải lại, vào lại tab Chào giá của đúng gói và chạy tiếp; tab hoặc Chrome bị đóng thì mở lại. Còn dưới 15 giây mà trang vẫn đọc được thì KHÔNG tải lại. Tab đang ở trang khác hoặc bước khác thì mở tab riêng, không giành tab của người dùng. Hết đăng nhập, captcha: báo người dùng tự làm rồi chạy tiếp. Tắt được bằng ô "Tự tải lại khi muasamcong bị lỗi". Thử: `build/thu_tai_lai.py` (16 kiểu lỗi, trang mẫu). Chưa kiểm chứng trên muasamcong thật. |
| Gói và giá sàn đã lưu | Lưu ở `goi_da_luu.json` trong thư mục dữ liệu, dùng chung cho mọi phiên; localStorage chỉ là bản sao, bản nào mới hơn thì dùng. Thử trọn đường dùng (cài mới, ba kiểu chạy bot, nâng cấp từ bản cũ): `build/thu_duong_dung.py` |
| Giá chào và giờ chốt | Mọi giá = giá thấp nhất đang hiện − số nguyên lần bước giảm đã nhập, không dưới giá sàn (`engine.gia_theo_buoc`). Chốt giây cuối: mức "sát giá sàn nhất" hoặc "thấp hơn N bước", đọc lại giá tới sát giờ, đối thủ hạ thì làm lại hộp xác nhận. Đồng hồ trang vẽ lại chậm tới 1 giây nên chỉ tin cận trên (`_cap_nhat_tick`). Đo: `build/do_chot.py` |
| Bộ cài .exe | Tự đóng gói bằng GitHub Actions, bản 1.3.0 đã build thành công (14/12/2026). **Chưa cài thử trên Windows thật** |

## Nơi lưu
- **Mã nguồn:** GitHub riêng tư `airdustervn/toolbid` (nhánh `main`). Đóng gói .exe: tab Actions → *Build Tool Bid* → Run workflow → tải Artifacts.
- **Máy chủ bản quyền:** Supabase, dự án `toolbid-license` (id `vxhxjgiwrjiiexbeobge`, vùng Singapore, tổ chức airdustervn's Org).
  - Hàm: `https://vxhxjgiwrjiiexbeobge.supabase.co/functions/v1/license` (mã nguồn: `license_server/license/index.ts`)
  - Bảng: `licenses`, `activations`, `audit_log`, `app_config` (khóa ký + mật khẩu quản trị dạng băm). Khóa RLS toàn bộ, chỉ hàm máy chủ đọc/ghi.
  - Khóa công khai trong app: `VGrbEcyk5pTZXMGvva8VQeuIXsBZrvUoi5rLGhzrQW4` (`app/license.py`)
- **Mật khẩu quản trị và khóa bí mật:** trong gói riêng `ToolBid_BiMat.zip` – không đưa vào GitHub, không gửi ai.

## Thiết kế, demo (trên claude.ai)
- Thiết kế website Tool Bid: https://claude.ai/artifact/76c7N8JMryHCkmrpUS3PMm
- Thiết kế 4 màn hình phần mềm: https://claude.ai/artifact/QTzVWJAvWbJfaCd9uLoQes
- Mô phỏng 200 ván / chiến thuật giá sàn: https://claude.ai/artifact/BPTteBsPNiXi6UxJD9cn7B
- Xem bot chạy trực tiếp (màn hình giả lập): https://claude.ai/artifact/AB1VfQMWHB5EqpvmWGxoJn
- Video giới thiệu gửi khách: `marketing/ToolBid_video_gioi_thieu.mp4`
- So sánh thị trường và đề xuất giá bán: https://claude.ai/artifact/SJAGEhZ2MoWvhA3MA3m8P3

## Đề xuất giá (chưa chốt, chưa VAT)
| Gói | Máy | Thời hạn | Giá |
|---|---|---|---|
| Dùng thử | 1 | 14 ngày | 0 |
| Tháng | 1 | 1 tháng | 1.500.000 |
| **Cơ bản (gói chính)** | 1 | 12 tháng | **12.000.000** |
| Doanh nghiệp | 3 | 12 tháng | 24.000.000 |
| Thêm máy | +1 | theo gói | 5.000.000/máy/năm |
| Đại lý / tư vấn đấu thầu | 10, nhiều mã số thuế | 12 tháng | 60–80 triệu |
| Vĩnh viễn | 1 | dùng mãi, gồm 12 tháng cập nhật | 30.000.000 + 6.000.000/năm phí cập nhật |

Căn cứ: năm 2025 có 6.574 gói chào giá trực tuyến, tổng ~3.958,5 tỷ (bình quân ~600 triệu/gói); DauThau.info VIP1/VIP2 17,5 triệu, VIP3 21 triệu/năm; Anovatech và BidWinner không công bố giá. Máy chủ bản quyền hiện mới có 3 gói (Dùng thử, Cơ bản, Chuyên nghiệp) – khi chốt giá cần thêm gói Tháng, Doanh nghiệp, Đại lý, Vĩnh viễn vào `PLANS` trong `license_server/license/index.ts` và triển khai lại hàm `license`.

## Cấu trúc thư mục
```
ToolBid/
  app/            phan_tich_gia.py (đọc Excel, tính giá sàn có lãi), toolbid_app.py (lõi + máy chủ giao diện 127.0.0.1), engine.py (quy luật), bot.py (đọc/chào giá),
                  license.py (bản quyền), ui/index.html (giao diện), mock_muasamcong.html + chay_thu.pyw (chạy thử),
                  launcher.py (điểm vào bản .exe, --chay-thu)
  admin/          QuanTri_BanQuyen_ToolBid.html (trang quản trị, KHÔNG gửi khách)
  build/          installer.iss (Inno Setup)
  .github/        workflows/build-windows.yml (đóng gói .exe)
  CaiDat_ToolBid.bat, cai_dat.ps1, go_bo.ps1   bộ cài nhanh không cần build
  license_server/ license/index.ts (hàm Supabase)
  marketing/      video giới thiệu
```

## Chạy thử nhanh trên máy mới (Windows)
1. Cài Python 3.12 và Google Chrome.
2. `pip install playwright==1.63.0 "cryptography>=42" "openpyxl>=3.1"`
3. Chạy thử không cần bản quyền: `python app/chay_thu.pyw` (bot chỉ chạy trên trang giả lập).
4. Chạy thật: `python app/toolbid_app.py` → Cài đặt → nhập mã bản quyền.

## Việc tiếp theo
1. Cài `ToolBid_Setup_1.3.0.exe` trên một máy Windows, tạo mã gói Dùng thử ở trang quản trị, kích hoạt, kiểm tra máy hiện trong "Máy đã kích hoạt".
2. Chạy một phiên thật trên muasamcong ở chế độ **Đề xuất** để xác nhận bot đọc đúng giá, hạng và đồng hồ; với Chốt giây cuối, xem nhật ký dòng "Giờ đóng phiên" (lệch giờ, sai số, độ trễ mạng) và dòng "Chốt …" (bấm lúc còn X giây, ước tính hệ thống nhận lúc còn Y giây), đối chiếu với "Thời gian chào giá cuối cùng" trong bảng kết quả để chỉnh ô "Chốt: trước giờ đóng"; nếu trang có dòng ghi giờ kết thúc, chỉnh mẫu `MAU_GIO_DONG` trong `bot.py`; chỉnh nhãn đọc trong `app/bot.py` (lớp `ManHinhMuaSamCong`) nếu giao diện thật khác video.
3. Hỗ trợ gói chia nhiều lô (mỗi lô một ô giá, nút chào riêng).
4. Cảnh báo qua Zalo OA (hiện dùng Telegram).
5. Ký số mã (code signing) cho file .exe để bỏ cảnh báo SmartScreen.
6. Điều khoản sử dụng, hóa đơn khi bán.
7. Chốt bảng giá, cập nhật các gói trên máy chủ bản quyền; gọi hỏi giá Anovatech (0968 326 427) và BidWinner.

## Công thức giá thấp nhất còn lãi
C = Σ khối lượng × đơn giá vốn (chưa VAT); O = chi phí khác bằng tiền; p = chi phí khác theo % giá chào chưa VAT; m = lãi tối thiểu % trên giá chào chưa VAT.
Giá sàn có lãi = (C + O) / (1 − p − m) × (1 + VAT), làm tròn lên 1.000 đ. Giá sàn hiệu lực = max(giá nhập tay, giá sàn có lãi).

## Lưu ý pháp lý / vận hành
- Bot không lưu mật khẩu, không lưu mã PIN chứng thư; đăng nhập và ký số đơn dự thầu do người dùng tự làm.
- Giá sàn chỉ lưu trên máy khách, máy chủ Tool Bid không biết – tránh rủi ro thông thầu.
- Căn cứ hiện hành về chào giá trực tuyến: Nghị định 214/2025/NĐ-CP (thay Nghị định 24/2024).
