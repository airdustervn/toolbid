"""Nhận diện màn hình "Lập hồ sơ dự thầu" (e-HSDT) trên muasamcong – CHỈ ĐỌC.

Dùng cho gói đấu thầu rộng rãi / chào hàng cạnh tranh nộp hồ sơ qua mạng (không có phiên chào giá trực tuyến).
Tool Bid đọc thông tin gói, các ô đang điền và kiểm tra những chỗ hay sót. Tool Bid KHÔNG điền, KHÔNG bấm
Lưu / Lập e-HSDT / Nộp và không ký số: các thao tác đó người dùng tự làm.
"""
import re

_JS = r"""() => {
  const vis = e => !!(e && e.offsetParent);
  const rows = {};
  document.querySelectorAll('input,select').forEach(e => {
    if (!vis(e)) return;
    const row = e.closest('.row') || e.parentElement;
    if (!row) return;
    const lab = (row.innerText || '').trim().split('\n')[0].trim();
    if (!lab || rows[lab]) return;
    let val = e.value;
    if (e.tagName === 'SELECT') val = e.selectedIndex >= 0 ? e.options[e.selectedIndex].text.trim() : '';
    const min = ((row.innerText || '').match(/Tối thiểu là\s*(\d+)/) || [])[1];
    rows[lab] = {val: (val || '').trim(), dis: e.disabled, type: e.type, min: min ? +min : null};
  });
  const cb = Array.from(document.querySelectorAll('input[type=checkbox]')).filter(vis)
    .find(e => /Cam kết/i.test((e.closest('label,div') || {}).innerText || ''));
  const btn = t => { const b = Array.from(document.querySelectorAll('button')).filter(vis).find(x => (x.innerText || '').trim().startsWith(t));
                     return b ? !b.disabled : null; };
  return {rows, cam_ket: cb ? cb.checked : null, nut_lap: btn('Lập e-HSDT'), nut_luu: btn('Lưu')};
}"""

_NHAN = {
    "ma_so_thue": "Mã số thuế", "ten_nha_thau": "Tên nhà thầu", "ten_goi": "Tên gói thầu",
    "hinh_thuc": "Hình thức lựa chọn nhà thầu", "phuong_thuc": "Phương thức lựa chọn nhà thầu",
    "chu_dau_tu": "Chủ đầu tư",
}


def _so(s):
    d = re.sub(r"[^\d]", "", s or "")
    return int(d) if d else None


def _sau_nhan(text, nhan):
    """Giá trị nằm ở dòng có chữ ngay sau dòng nhãn (bố cục 2 cột của muasamcong)."""
    lines = [x.strip() for x in text.splitlines()]
    for i, x in enumerate(lines):
        if x == nhan:
            for y in lines[i + 1:i + 6]:
                if y:
                    return y
    return ""


def la_man_hinh_hsdt(page):
    return "/bid-proposals/" in page.url


def doc(page):
    """Trả về dict thông tin màn hình Lập e-HSDT, hoặc None nếu tab này không phải màn hình đó."""
    if not la_man_hinh_hsdt(page):
        return None
    text = page.locator("body").inner_text(timeout=3000)
    if "Nội dung dự thầu" not in text:
        return None
    m = re.search(r"Số TBMT/HSYC:\s*(\S+)", text)
    ma = m.group(1) if m else (re.search(r"/bid-proposals/(IB\w+|[A-Z]{2}\d+)", page.url) or [None, ""])[1]
    han = (re.search(r"Hạn nộp:\s*([^\n]+)", text) or [None, ""])[1].strip()
    con = re.search(r"Thời gian còn lại:\s*(\d+)\s*ngày\s*(\d+)\s*giờ\s*(\d+)\s*phút\s*(\d+)\s*giây", text)
    con_lai = (int(con[1]) * 86400 + int(con[2]) * 3600 + int(con[3]) * 60 + int(con[4])) if con else None
    info = {k: _sau_nhan(text, v) for k, v in _NHAN.items()}
    if not info["ten_goi"]:
        info["ten_goi"] = (re.search(r"Tên gói thầu:\s*([^\n]+)", text) or [None, ""])[1].strip()
    f = page.evaluate(_JS)
    r = f.get("rows", {})
    g = lambda nhan: (r.get(nhan) or {})
    o = {
        "loai": "hsdt", "ma": ma, "han_nop": han, "con_lai": con_lai, "url": page.url, **info,
        "gia_du_thau": _so(g("Giá dự thầu").get("val")),
        "ty_le_giam": g("Tỷ lệ giảm giá").get("val", ""),
        "gia_sau_giam": _so(g("Giá dự thầu sau giảm giá").get("val")),
        "hieu_luc": _so(g("Hiệu lực E-HSDT").get("val")), "hieu_luc_min": g("Hiệu lực E-HSDT").get("min"),
        "bao_dam": _so(g("Bảo đảm dự thầu").get("val")),
        "hieu_luc_bd": _so(g("Hiệu lực của Bảo đảm dự thầu").get("val")),
        "hieu_luc_bd_min": g("Hiệu lực của Bảo đảm dự thầu").get("min"),
        "phan_loai": g("Phân loại nhà thầu sản xuất/thương mại?").get("val", ""),
        "cam_ket": f.get("cam_ket"), "nut_lap": f.get("nut_lap"),
    }
    o["viec_can_lam"] = kiem_tra(o)
    return o


def kiem_tra(o):
    v = []
    if not o["gia_du_thau"]:
        v.append("Giá dự thầu đang trống: nhập bảng giá dự thầu (tab Biểu mẫu) để hệ thống tự kết xuất.")
    if o["hieu_luc_min"] and (o["hieu_luc"] or 0) < o["hieu_luc_min"]:
        v.append(f"Hiệu lực E-HSDT phải từ {o['hieu_luc_min']} ngày.")
    if o["hieu_luc_bd_min"] and (o["hieu_luc_bd"] or 0) < o["hieu_luc_bd_min"]:
        v.append(f"Hiệu lực bảo đảm dự thầu phải từ {o['hieu_luc_bd_min']} ngày (đang để {o['hieu_luc_bd'] or 'trống'}).")
    if not o["phan_loai"] or o["phan_loai"] == "Chọn":
        v.append("Chưa chọn Phân loại nhà thầu sản xuất/thương mại.")
    if o["cam_ket"] is False:
        v.append("Chưa tick Cam kết tham dự thầu.")
    if o["con_lai"] is not None and o["con_lai"] < 86400:
        v.append("Còn dưới 1 ngày tới hạn nộp: nên nộp sớm để kịp xử lý nếu hệ thống lỗi.")
    return v
