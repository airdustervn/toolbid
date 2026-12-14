# Tool Bid – bàn giao để làm tiếp (cập nhật 14/12/2026, bản 1.3.0)

## Tool Bid là gì
Phần mềm Windows cho nhà thầu: theo dõi phiên **chào giá trực tuyến rút gọn** trên muasamcong và **tự chào giá** theo quy luật (giá sàn, giảm k bước, chạy suốt phiên / X phút cuối, chốt cuối, chế độ Đề xuất). Bán theo **mã bản quyền**.

## Trạng thái hiện tại – bản 1.3.0
| Phần | Tình trạng |
|---|---|
| Phần mềm (giao diện 4 màn hình, bot, lịch sử, Telegram) | Xong, đã chạy trọn phiên trên trang giả lập |
| Đọc màn hình muasamcong | Theo bố cục video hướng dẫn chính thức (nhãn chữ: Thời gian còn lại, Giá thấp nhất hiện tại, Giá trần, Bước giá, Giá của bạn hiện tại, Hạng; thao tác gõ giá → Enter → Chào giá → Đóng). **Chưa chạy trên muasamcong thật** |
| Bản quyền (kích hoạt, 7 ngày offline, khóa/gia hạn/gỡ máy) | Xong, máy chủ thật đã kiểm thử đủ trường hợp |
| Trang quản trị bản quyền | Xong (`admin/QuanTri_BanQuyen_ToolBid.html`) |
| Phân tích giá Excel (giá thấp nhất còn lãi) | Xong (bản 1.2.0). File mẫu `app/ui/mau_phan_tich_gia.xlsx`; công thức trong `app/phan_tich_gia.py`. Mặc định bắt buộc có file trước khi bật bot; bot không bao giờ chào dưới giá còn lãi; chặn khi giá trần không có lãi hoặc file của gói khác. Đã kiểm thử 5 trường hợp trên trang giả lập |
| Chế độ Chốt giây cuối | Xong (bản 1.3.0), là mặc định. Lý do: phiên thật 14/12/2026 cả 3 người đứng đầu đều chào trong 7 giây cuối, người thắng ở 59,45 giây; kiểu phản ứng mỗi lần bị vượt (~1 giây/lần) sẽ luôn thua. Cách chạy: im lặng suốt phiên; còn 10 giây thì điền sẵn giá chốt (= giá sàn hiệu lực gồm giá còn lãi, làm tròn lên theo bước giá) + Enter; bấm Chào giá khi còn (độ trễ ước tính + dư an toàn 1,5 giây); lỗi thì thử lại 1 lần. Giờ kết thúc ước lượng theo đồng hồ máy từ lúc đồng hồ trang nhảy số. Mã: `_nhip_chot` trong `toolbid_app.py`, `dien_gia`/`bam_chao` trong `bot.py`. Đã thử trên trang giả lập có đối thủ bắn ở 0,5–0,6 giây cuối (tham số `tre`, `ban_cuoi`, `san_b`): sàn thấp hơn đối thủ → thắng; cao hơn → hạng 2, không chào dưới sàn; độ trễ 0,8 giây vẫn kịp |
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
2. Chạy một phiên thật trên muasamcong ở chế độ **Đề xuất** để xác nhận bot đọc đúng giá, hạng và đồng hồ; với Chốt giây cuối, xem nhật ký phiên dòng "hệ thống nhận sau X giây" để chỉnh ô "Chốt: dư an toàn" (nếu độ trễ thật > 1 giây thì tăng lên 2); chỉnh nhãn đọc trong `app/bot.py` (lớp `ManHinhMuaSamCong`) nếu giao diện thật khác video.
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
