"""Phân tích giá từ file Excel: tính giá chào thấp nhất vẫn còn lãi.

File Excel có 2 trang (đúng theo file mẫu mau_phan_tich_gia.xlsx):
  Trang 1 "HangMuc":  STT | Hạng mục | ĐVT | Khối lượng | Đơn giá vốn (chưa VAT) | Thành tiền
  Trang 2 "ThongSo":  các dòng "nhãn | giá trị":
      Mã TBMT, Tên gói thầu, Thuế GTGT (%), Lãi tối thiểu (% trên giá chào chưa VAT)
    và bảng "Chi phí khác":  Khoản mục | Cách tính ("Số tiền" hoặc "% giá chào") | Giá trị

Công thức (giá chào P đã gồm VAT, P0 = P / (1 + VAT)):
  C  = Σ khối lượng × đơn giá vốn
  O  = Σ chi phí khác tính bằng số tiền
  p  = Σ chi phí khác tính theo % giá chào chưa VAT (bảo hành, lãi vay, phí bảo lãnh…)
  m  = lãi tối thiểu % trên giá chào chưa VAT
  Lãi tại P0 = P0 − C − O − p·P0  ≥ m·P0   ⇔   P0 ≥ (C + O) / (1 − p − m)
  Giá sàn có lãi = (C + O) / (1 − p − m) × (1 + VAT), làm tròn LÊN tới 1.000 đ
Bản thân "Thành tiền" trong file không được dùng (tự tính lại), để công thức Excel sai/chưa tính không làm sai giá sàn.
"""
import math
import re
import unicodedata


def _norm(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9%]+", " ", s).strip()


def _num(v):
    """Đọc số kiểu Việt Nam: 1.234.567 / 1,234,567 / 10% / 0,1 / số thực."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(" ", "").replace("đ", "").replace("VND", "").replace("vnd", "")
    pct = s.endswith("%")
    s = s.rstrip("%")
    if re.fullmatch(r"-?\d{1,3}([.,]\d{3})+", s):        # 1.234.567 hoặc 1,234,567
        s = re.sub(r"[.,]", "", s)
    else:
        s = s.replace(",", ".")
    try:
        x = float(s)
    except ValueError:
        return None
    return x / 100 if pct else x


def _pct(v):
    """Phần trăm: số nhập là điểm phần trăm (10 → 10%, 0,5 → 0,5%); chuỗi "10%" hoặc ô Excel định dạng % → đúng giá trị đó."""
    x = _num(v)
    if x is None:
        return None
    if isinstance(v, str) and v.strip().endswith("%"):
        return x
    return x / 100


class LoiPhanTich(Exception):
    pass


def doc_file(path_or_bytes):
    import io
    from openpyxl import load_workbook
    src = io.BytesIO(path_or_bytes) if isinstance(path_or_bytes, (bytes, bytearray)) else path_or_bytes
    try:
        wb = load_workbook(src, data_only=True)
    except Exception as e:
        raise LoiPhanTich("Không đọc được file Excel (.xlsx). Hãy dùng file mẫu của Tool Bid.") from e
    sheets = wb.worksheets
    by_name = {_norm(ws.title).replace(" ", ""): ws for ws in sheets}
    ws_hm = by_name.get("hangmuc") or sheets[0]
    ws_ts = by_name.get("thongso") or (sheets[1] if len(sheets) > 1 else None)
    def doc(ws):
        # ô định dạng % (Excel lưu 0,05 cho 5%) → chuỗi "5%" để không bị hiểu nhầm
        out = []
        for r in ws.iter_rows():
            out.append([f"{c.value * 100:g}%" if isinstance(c.value, (int, float)) and "%" in (c.number_format or "")
                        else c.value for c in r])
        return out
    rows_hm = doc(ws_hm)
    rows_ts = doc(ws_ts) if ws_ts else []
    return phan_tich(rows_hm, rows_ts)


def phan_tich(rows_hm, rows_ts):
    canh_bao = []
    # ---- hạng mục ----
    hdr_i, col = None, {}
    for i, r in enumerate(rows_hm[:30]):
        n = [_norm(c) for c in r]
        if any("khoi luong" in x or x == "so luong" for x in n) and any("gia von" in x or "don gia" in x for x in n):
            hdr_i = i
            for j, x in enumerate(n):
                if "hang muc" in x or "ten hang" in x or "danh muc" in x:
                    col.setdefault("ten", j)
                elif x in ("dvt", "don vi tinh") or "don vi" in x:
                    col.setdefault("dvt", j)
                elif "khoi luong" in x or x == "so luong":
                    col.setdefault("kl", j)
                elif "gia von" in x or ("don gia" in x and "kl" in col):
                    col.setdefault("gv", j)
            break
    if hdr_i is None or "kl" not in col or "gv" not in col:
        raise LoiPhanTich("Trang hạng mục cần có cột 'Khối lượng' và 'Đơn giá vốn'. Hãy dùng file mẫu.")
    items = []
    for r in rows_hm[hdr_i + 1:]:
        ten = r[col["ten"]] if "ten" in col and col["ten"] < len(r) else None
        kl = _num(r[col["kl"]]) if col["kl"] < len(r) else None
        gv = _num(r[col["gv"]]) if col["gv"] < len(r) else None
        if not ten and kl is None and gv is None:
            continue
        if ten and _norm(ten).startswith("tong"):
            break
        if kl is None or gv is None:
            canh_bao.append(f"Bỏ qua dòng '{ten}': thiếu khối lượng hoặc đơn giá vốn.")
            continue
        if kl < 0 or gv < 0:
            raise LoiPhanTich(f"Dòng '{ten}' có số âm.")
        items.append({"ten": str(ten or "").strip(), "dvt": str(r[col["dvt"]] or "") if "dvt" in col and col["dvt"] < len(r) else "",
                      "kl": kl, "gv": gv, "tt": kl * gv})
    if not items:
        raise LoiPhanTich("Không thấy hạng mục nào có khối lượng và đơn giá vốn.")

    # ---- thông số + chi phí khác ----
    ts = {"ma": "", "ten_goi": "", "vat": None, "lai": None}
    chi_phi = []
    in_cp = False
    for r in rows_ts:
        cells = [c for c in r]
        if not any(c not in (None, "") for c in cells):
            continue
        k = _norm(cells[0]) if cells else ""
        if "chi phi khac" in k and all(c in (None, "") for c in cells[1:]):
            in_cp = True
            continue
        if in_cp:
            if k.startswith("khoan muc") or k.startswith("stt"):
                continue
            if k.startswith("tong"):
                in_cp = False
                continue
            cach = _norm(cells[1]) if len(cells) > 1 else ""
            val = cells[2] if len(cells) > 2 else None
            if val in (None, "") and len(cells) > 1:
                val, cach = cells[1], ("%" if isinstance(cells[1], str) and "%" in cells[1] else "so tien")
            if val in (None, ""):
                continue
            theo_pt = "%" in cach or "gia chao" in cach or "phan tram" in cach
            v = _pct(val) if theo_pt else _num(val)
            if v is None:
                canh_bao.append(f"Bỏ qua chi phí '{cells[0]}': giá trị không đọc được.")
                continue
            chi_phi.append({"ten": str(cells[0]).strip(), "kieu": "pt" if theo_pt else "tien", "gia_tri": v})
            continue
        v = cells[1] if len(cells) > 1 else None
        if "ma tbmt" in k or k.startswith("ma goi"):
            ts["ma"] = str(v or "").strip()
        elif "ten goi" in k:
            ts["ten_goi"] = str(v or "").strip()
        elif "thue gtgt" in k or k.startswith("vat"):
            ts["vat"] = _pct(v)
        elif "lai toi thieu" in k:
            ts["lai"] = _pct(v)

    if ts["vat"] is None:
        ts["vat"] = 0.10
        canh_bao.append("Không thấy 'Thuế GTGT (%)', tạm tính 10%.")
    if ts["lai"] is None:
        ts["lai"] = 0.0
        canh_bao.append("Không thấy 'Lãi tối thiểu (%)', tạm tính 0% (chỉ hòa vốn).")
    if not (0 <= ts["vat"] < 1) or not (0 <= ts["lai"] < 1):
        raise LoiPhanTich("Thuế GTGT hoặc lãi tối thiểu không hợp lệ.")

    C = sum(i["tt"] for i in items)
    O = sum(c["gia_tri"] for c in chi_phi if c["kieu"] == "tien")
    p = sum(c["gia_tri"] for c in chi_phi if c["kieu"] == "pt")
    m = ts["lai"]
    if p + m >= 0.95:
        raise LoiPhanTich("Tổng % chi phí theo giá chào và % lãi quá lớn (≥ 95%).")
    san_chua_vat = (C + O) / (1 - p - m)
    san = int(math.ceil(san_chua_vat * (1 + ts["vat"]) / 1000.0) * 1000)
    hoa_von = int(math.ceil((C + O) / (1 - p) * (1 + ts["vat"]) / 1000.0) * 1000)
    return {"ma": ts["ma"], "ten_goi": ts["ten_goi"], "vat": ts["vat"], "lai_toi_thieu": m,
            "gia_von": round(C), "chi_phi_tien": round(O), "chi_phi_pt": p, "so_hang_muc": len(items),
            "hang_muc": items[:200], "chi_phi": chi_phi,
            "gia_san_co_lai": san, "gia_hoa_von": hoa_von, "canh_bao": canh_bao}


def lai_tai_gia(pt, gia):
    """Lãi (đồng) và % lãi trên giá chưa VAT nếu trúng ở giá `gia` (đã gồm VAT)."""
    if not pt or not gia:
        return None
    p0 = gia / (1 + pt["vat"])
    lai = p0 - pt["gia_von"] - pt["chi_phi_tien"] - pt["chi_phi_pt"] * p0
    return {"lai": round(lai), "ty_le": lai / p0 if p0 else 0}


def tao_file_mau(path):
    """Tạo file Excel mẫu có công thức để khách tự thấy tổng."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
    wb = Workbook()
    hd = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="111111")
    inp = PatternFill("solid", fgColor="FFF4CC")
    thin = Border(bottom=Side(style="thin", color="DDDDDD"))
    ws = wb.active
    ws.title = "HangMuc"
    ws.append(["PHÂN TÍCH GIÁ VỐN – TOOL BID   (ô vàng là ô cần nhập; giá vốn CHƯA gồm VAT)"])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([])
    ws.append(["STT", "Hạng mục", "ĐVT", "Khối lượng", "Đơn giá vốn (chưa VAT)", "Thành tiền"])
    for c in ws[3]:
        c.font, c.fill = hd, fill
    mau = [("Máy photocopy đa chức năng A3", "cái", 5, 40_000_000), ("Bộ mực in kèm theo", "bộ", 5, 1_200_000)]
    for i, (t, d, k, g) in enumerate(mau, start=1):
        r = 3 + i
        ws.append([i, t, d, k, g, f"=D{r}*E{r}"])
    for r in range(4, 4 + 20):
        for c in "BCDE":
            ws[f"{c}{r}"].fill = inp
        ws[f"F{r}"].value = ws[f"F{r}"].value or f'=IF(D{r}="","",D{r}*E{r})'
        for c in "DEF":
            ws[f"{c}{r}"].number_format = "#,##0"
    ws["B25"], ws["F25"] = "Tổng giá vốn", "=SUM(F4:F24)"
    ws["B25"].font = ws["F25"].font = Font(bold=True)
    ws["F25"].number_format = "#,##0"
    for c, w in zip("ABCDEF", (6, 42, 8, 12, 24, 18)):
        ws.column_dimensions[c].width = w

    t = wb.create_sheet("ThongSo")
    t.append(["THÔNG SỐ GÓI THẦU VÀ CHI PHÍ"])
    t["A1"].font = Font(bold=True, size=13)
    t.append([])
    for k, v in [("Mã TBMT", "IB0000000000"), ("Tên gói thầu", "Mua sắm máy photocopy"), ("Thuế GTGT (%)", 10),
                 ("Lãi tối thiểu (% trên giá chào chưa VAT)", 5)]:
        t.append([k, v])
        t.cell(row=t.max_row, column=2).fill = inp
    t.append([])
    t.append(["Chi phí khác"])
    t.cell(row=t.max_row, column=1).font = Font(bold=True)
    t.append(["Khoản mục", "Cách tính", "Giá trị"])
    for c in t[t.max_row]:
        c.font, c.fill = hd, fill
    for row in [("Vận chuyển, lắp đặt", "Số tiền", 3_000_000), ("Đào tạo, hướng dẫn sử dụng", "Số tiền", 1_000_000),
                ("Dự phòng bảo hành", "% giá chào", 1), ("Lãi vay vốn lưu động", "% giá chào", 0.5),
                ("Phí bảo lãnh thực hiện hợp đồng", "% giá chào", 0.3)]:
        t.append(list(row))
        for c in (1, 2, 3):
            t.cell(row=t.max_row, column=c).fill = inp
        t.cell(row=t.max_row, column=3).number_format = "#,##0.##"
    for _ in range(5):
        t.append([None, None, None])
        for c in (1, 2, 3):
            t.cell(row=t.max_row, column=c).fill = inp
    t.append([])
    t.append(["Ghi chú: Cách tính = \"Số tiền\" (đồng, chưa VAT) hoặc \"% giá chào\" (phần trăm trên giá chào chưa VAT)."])
    t.append(["Tool Bid tự tính: Giá sàn có lãi = (Tổng giá vốn + chi phí số tiền) / (1 − %chi phí theo giá − %lãi) × (1 + VAT)."])
    for c, w in zip("ABC", (44, 18, 16)):
        t.column_dimensions[c].width = w
    wb.save(path)


if __name__ == "__main__":
    import sys
    tao_file_mau(sys.argv[1] if len(sys.argv) > 1 else "mau_phan_tich_gia.xlsx")
