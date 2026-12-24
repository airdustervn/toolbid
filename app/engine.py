"""Lõi quy luật chào giá của Tool Bid – không phụ thuộc trình duyệt, dễ kiểm thử."""
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Rules:
    gia_san: int                      # Giá thấp nhất chấp nhận được (bắt buộc)
    so_buoc_giam: int = 1             # Mỗi lần giảm bao nhiêu bước giá so với giá thấp nhất hiện tại
    bat_dau_truoc_ket_thuc_giay: int = 0   # 0 = chạy suốt phiên; >0 = chỉ bid trong X giây cuối
    chot_cuoi_giay: int = 0           # >0: bắn thêm 1 lần chắc chắn khi còn X giây (nếu chưa hạng 1)
    so_lan_bid_toi_da: int = 50
    khoang_nghi_giay: float = 2.0     # Tối thiểu giữa 2 lần bid
    che_do: str = "tu_dong"           # "tu_dong" | "de_xuat" (chỉ báo, không bấm)


@dataclass
class Snapshot:
    gia_tran: int
    buoc_gia: int
    gia_thap_nhat: Optional[int]      # None nếu chưa ai chào
    gia_cua_toi: Optional[int]        # None nếu mình chưa chào
    thu_hang: Optional[int]           # 1 = đang dẫn
    con_lai_giay: float


@dataclass
class Decision:
    hanh_dong: str                    # "cho" | "bid" | "de_xuat" | "dung"
    gia: Optional[int] = None
    ly_do: str = ""


@dataclass
class State:
    so_lan_da_bid: int = 0
    lan_bid_cuoi: float = -1e9        # thời điểm (time.monotonic) lần bid cuối
    da_cham_san: bool = False
    log: list = field(default_factory=list)


def lam_tron_xuong(gia: int, buoc: int, goc: int) -> int:
    """Làm tròn xuống theo lưới bước giá tính từ giá trần (tránh số lẻ)."""
    if buoc <= 0:
        return gia
    so_buoc = -(-(goc - gia) // buoc)   # ceil
    return goc - so_buoc * buoc


def vnd(n) -> str:
    return f"{n:,}".replace(",", ".")


def quyet_dinh(s: Snapshot, r: Rules, st: State, bay_gio: float) -> Decision:
    if s.con_lai_giay <= 0:
        return Decision("dung", ly_do="Phiên đã kết thúc")
    if s.thu_hang == 1:
        return Decision("cho", ly_do="Đang hạng 1")
    if st.da_cham_san:
        return Decision("cho", ly_do="Đã chạm giá sàn – không giảm thêm")

    trong_cua_so = (r.bat_dau_truoc_ket_thuc_giay <= 0
                    or s.con_lai_giay <= r.bat_dau_truoc_ket_thuc_giay)
    gio_chot = r.chot_cuoi_giay > 0 and s.con_lai_giay <= r.chot_cuoi_giay
    if not (trong_cua_so or gio_chot):
        return Decision("cho", ly_do=f"Chưa tới giờ chạy, còn {s.con_lai_giay:.0f} giây")

    if st.so_lan_da_bid >= r.so_lan_bid_toi_da:
        return Decision("cho", ly_do="Đã đạt số lần bid tối đa – cần người duyệt")
    if bay_gio - st.lan_bid_cuoi < r.khoang_nghi_giay and not gio_chot:
        return Decision("cho", ly_do="Đang trong khoảng nghỉ giữa 2 lần bid")

    moc = s.gia_thap_nhat if s.gia_thap_nhat is not None else s.gia_tran + s.buoc_gia
    gia_moi = moc - r.so_buoc_giam * s.buoc_gia
    if s.gia_cua_toi is not None:
        gia_moi = min(gia_moi, s.gia_cua_toi - s.buoc_gia)
    gia_moi = min(gia_moi, s.gia_tran)
    # Không làm tròn theo lưới tính từ giá trần: muasamcong nhận giá lẻ (vd trần 1.147.392.000, có người chào 1.143.000.000),
    # chỉ cần thấp hơn giá cũ ít nhất 1 bước giá. Làm tròn sẽ hạ giá thừa tới gần 1 bước.

    if gia_moi < r.gia_san:
        # Thử giảm ít hơn: chỉ đúng 1 bước dưới giá thấp nhất
        gia_1_buoc = moc - s.buoc_gia
        if s.gia_cua_toi is not None:
            gia_1_buoc = min(gia_1_buoc, s.gia_cua_toi - s.buoc_gia)
        if gia_1_buoc >= r.gia_san and (s.gia_cua_toi is None or gia_1_buoc < s.gia_cua_toi):
            gia_moi = gia_1_buoc
        else:
            st.da_cham_san = True
            return Decision("dung", ly_do=f"Muốn vượt phải chào ≤ {vnd(gia_1_buoc)} đ, thấp hơn giá sàn {vnd(r.gia_san)} đ")

    hanh_dong = "bid" if r.che_do == "tu_dong" else "de_xuat"
    return Decision(hanh_dong, gia_moi, (f"Mất hạng 1 (đang hạng {s.thu_hang})" if s.thu_hang else "Lần chào đầu")
                    + (f", giá thấp nhất {vnd(s.gia_thap_nhat)} đ" if s.gia_thap_nhat else ""))
