"""Tool Bid – phần mềm tự động chào giá trực tuyến.

Chạy:  python bot.py config.json
1. Phần mềm mở một cửa sổ Chrome riêng (lưu đăng nhập trong thư mục profile).
2. Bạn tự đăng nhập muasamcong, mở đúng màn hình phiên chào giá của gói thầu.
3. Quay lại cửa sổ dòng lệnh, nhấn Enter -> phần mềm bắt đầu theo dõi & tự chào giá.
"""
import csv
import json
import re
import unicodedata
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

def _E():
    """Lấy module engine (đã giải mã bằng khóa giấy phép), nạp nếu cần."""
    import sys
    m = sys.modules.get("engine")
    if m is not None:
        return m
    import nhan
    nhan.nap_engine()
    m = sys.modules.get("engine")
    if m is not None:
        return m
    import engine  # chạy từ mã nguồn
    return engine


# ---------- tiện ích ----------
def doc_so(text):
    """'1.234.567 VND' -> 1234567 ; '' / '-' -> None"""
    if text is None:
        return None
    so = re.sub(r"[^\d]", "", text)
    return int(so) if so else None


def doc_thoi_gian_con_lai(text):
    """'01:02:03' hoặc '02:03' hoặc '125' -> giây"""
    if not text:
        return None
    parts = re.findall(r"\d+", text)
    if not parts:
        return None
    total = 0
    for p in parts[-3:]:
        total = total * 60 + int(p)
    return total


def gui_canh_bao(cfg, noi_dung):
    print(f"   🔔 {noi_dung}")
    tg = cfg.get("telegram") or {}
    if tg.get("bot_token") and tg.get("chat_id"):
        try:
            data = urllib.parse.urlencode({"chat_id": tg["chat_id"],
                                           "text": f"[Tool Bid] {noi_dung}"}).encode()
            urllib.request.urlopen(
                f"https://api.telegram.org/bot{tg['bot_token']}/sendMessage", data, timeout=5)
        except Exception as e:  # cảnh báo lỗi không được làm dừng bot
            print(f"   (không gửi được Telegram: {e})")


class GhiLog:
    def __init__(self, path):
        self.path = Path(path)
        moi = not self.path.exists()
        self.f = self.path.open("a", newline="", encoding="utf-8-sig")
        self.w = csv.writer(self.f)
        if moi:
            self.w.writerow(["thoi_gian", "con_lai_s", "gia_thap_nhat", "gia_cua_toi",
                             "thu_hang", "hanh_dong", "gia", "ly_do"])

    def ghi(self, s, d):
        self.w.writerow([datetime.now().isoformat(timespec="milliseconds"),
                         round(s.con_lai_giay, 1), s.gia_thap_nhat, s.gia_cua_toi,
                         s.thu_hang, d.hanh_dong, d.gia, d.ly_do])
        self.f.flush()


# ---------- đọc & thao tác trên trang ----------
class ManHinhPhien:
    def __init__(self, page, cfg):
        self.page = page
        self.sel = cfg["selectors"]
        self.cfg = cfg
        ket_thuc = cfg.get("thoi_diem_ket_thuc")  # "2026-12-13 08:00:00" (giờ máy)
        self.ket_thuc = (datetime.strptime(ket_thuc, "%Y-%m-%d %H:%M:%S").timestamp()
                         if ket_thuc else None)
        self.lech_gio = cfg.get("lech_gio_may_chu_giay", 0)

    def _text(self, key):
        sel = self.sel.get(key)
        if not sel:
            return None
        loc = self.page.locator(sel).first
        if loc.count() == 0:
            return None
        return loc.inner_text(timeout=2000).strip()

    def chup(self):
        gia_tran = doc_so(self._text("gia_tran")) or self.cfg.get("gia_tran")
        buoc = doc_so(self._text("buoc_gia")) or self.cfg.get("buoc_gia")
        if not gia_tran or not buoc:
            raise RuntimeError("Không đọc được giá trần / bước giá – kiểm tra selectors")
        if self.ket_thuc:
            con_lai = self.ket_thuc - (time.time() + self.lech_gio)
        else:
            con_lai = doc_thoi_gian_con_lai(self._text("thoi_gian_con_lai"))
            if con_lai is None:
                raise RuntimeError("Không đọc được thời gian còn lại – đặt 'thoi_diem_ket_thuc'")
        return _E().Snapshot(gia_tran=gia_tran, buoc_gia=buoc,
                        gia_thap_nhat=doc_so(self._text("gia_thap_nhat")),
                        gia_cua_toi=doc_so(self._text("gia_cua_toi")),
                        thu_hang=doc_so(self._text("thu_hang")),
                        con_lai_giay=con_lai)

    def chao_gia(self, gia):
        o = self.page.locator(self.sel["o_nhap_gia"]).first
        o.fill("")
        o.fill(str(gia))
        self.page.locator(self.sel["nut_chao_gia"]).first.click()
        xac_nhan = self.sel.get("nut_xac_nhan")
        if xac_nhan:
            try:
                self.page.locator(xac_nhan).first.click(timeout=3000)
            except Exception:
                pass  # không có hộp xác nhận thì bỏ qua


class HopThoaiLa(RuntimeError):
    """muasamcong đang mở một hộp thoại Tool Bid không nhận ra (hoặc giá trong hộp khác giá định chào): không bấm gì."""


class ManHinhMuaSamCong:
    """Đọc màn hình tab 'Chào giá' của muasamcong theo NHÃN CHỮ (không phụ thuộc mã HTML).

    Bố cục thật (theo video hướng dẫn chính thức):
      Thời gian còn lại: 00 Ngày : 02 Giờ : 20 Phút : 23 Giây
      [Ô cam]  Giá thấp nhất hiện tại 260.000.000 VND · Cập nhật mới nhất lúc ...
               Giá trần : 260.000.000 VND | Bước giá : 500.000 VND
      [Ô xanh] Giá của bạn hiện tại: 255.000.000 VND  (chưa chào: '_ VND') · Hạng 1
               ô nhập 'Điền tổng giá chào tại đây!' (bản cũ: 'Vui lòng chào giá tại đây!') + nút 'Chào giá'
      Chào giá: gõ giá → Enter (hệ thống kiểm tra đơn giá) → bấm 'Chào giá' → hộp
      'Chúc mừng bạn đã chào giá thành công!...' → bấm 'Đóng'.
    Chỉ hỗ trợ gói KHÔNG chia phần (lô). Gói nhiều lô: mỗi lô một khối riêng – bản sau.
    """
    MAU = {
        "gia_thap_nhat": r"Giá thấp nhất hiện tại\s*:?\s*([\d.,]+)\s*VND",
        "gia_tran": r"Giá trần\s*:?\s*([\d.,]+)\s*VND",
        "buoc_gia": r"Bước giá\s*:?\s*([\d.,]+)\s*VND",
        "gia_cua_toi": r"Giá của bạn hiện tại\s*:?\s*([\d.,]+|_)\s*VND",
        "thu_hang": r"Hạng\s*(\d+)",
    }
    MAU_GIO = (r"Thời gian còn lại\s*:?\s*(\d+)\s*Ngày\s*:?\s*(\d+)\s*Giờ\s*:?\s*"
               r"(\d+)\s*Phút\s*:?\s*(\d+)\s*Giây")

    def __init__(self, page, cfg):
        self.page = page
        self.cfg = cfg
        ket_thuc = cfg.get("thoi_diem_ket_thuc")
        self.ket_thuc = (datetime.strptime(ket_thuc, "%Y-%m-%d %H:%M:%S").timestamp()
                         if ket_thuc else None)
        self.lech_gio = cfg.get("lech_gio_may_chu_giay", 0)

    def _gia(self, text, key):
        m = re.search(self.MAU[key], text)
        if not m or m.group(1) == "_":
            return None
        return int(re.sub(r",\d+$", "", m.group(1)).replace(".", "").replace(",", ""))

    def chup(self):
        text = re.sub(r"[ \t ]+", " ", self.page.locator("body").inner_text(timeout=3000))
        self.van_ban = text              # để biết màn hình vừa đọc là của gói nào
        gia_tran, buoc = self._gia(text, "gia_tran"), self._gia(text, "buoc_gia")
        if not gia_tran or not buoc:
            raise RuntimeError("Không thấy 'Giá trần' / 'Bước giá' – đang ở đúng tab 'Chào giá' chưa?")
        if self.ket_thuc:
            con_lai = self.ket_thuc - (time.time() + self.lech_gio)
        else:
            m = re.search(self.MAU_GIO, text)
            if not m:
                raise RuntimeError("Không đọc được 'Thời gian còn lại'")
            d, h, p, s = map(int, m.groups())
            # Đồng hồ trang làm tròn XUỐNG (phiên thật 25/12/2026: hiện 00 giây suốt từ 13:59:59 tới 14:00:00):
            # hiện N nghĩa là còn tới N + 1 giây. Hiện 0 thì đếm tiếp 1 giây kể từ lúc bắt đầu hiện 0 rồi mới coi là hết giờ.
            n = ((d * 24 + h) * 60 + p) * 60 + s
            if n > 0:
                self._luc_so_0 = None
                con_lai = n + 1
            else:
                if getattr(self, "_luc_so_0", None) is None:
                    self._luc_so_0 = time.monotonic()
                con_lai = max(0.0, self._luc_so_0 + 1 - time.monotonic())
        m = re.search(self.MAU["thu_hang"], text)
        gia_toi = self._gia(text, "gia_cua_toi")
        return _E().Snapshot(gia_tran=gia_tran, buoc_gia=buoc,
                        gia_thap_nhat=self._gia(text, "gia_thap_nhat"),
                        gia_cua_toi=gia_toi,
                        thu_hang=int(m.group(1)) if (m and gia_toi) else None,
                        con_lai_giay=con_lai)

    _JS_TIM_O = r"""() => {
      const vis = e => { const r = e.getBoundingClientRect(), st = getComputedStyle(e);
                         return r.width > 0 && r.height > 0 && st.visibility !== 'hidden' && st.display !== 'none'; };
      document.querySelectorAll('[data-toolbid-gia]').forEach(e => e.removeAttribute('data-toolbid-gia'));
      const ins = [...document.querySelectorAll('input,textarea')].filter(vis);
      let o = ins.find(i => /(chào giá|giá chào) tại đây/i.test(i.placeholder || ''));
      let cach = 'placeholder';
      if (!o) {   // dự phòng: ô nhập gần nút "Chào giá" nhất
        const btn = [...document.querySelectorAll('button')].filter(b => vis(b) && (b.innerText || '').trim() === 'Chào giá');
        let best = null, kc = 1e9;
        for (const b of btn) { const rb = b.getBoundingClientRect();
          for (const i of ins) { if (i.type && !/text|number|tel|search/.test(i.type)) continue;
            const ri = i.getBoundingClientRect(), d = Math.hypot(rb.left - ri.right, (rb.top + rb.bottom - ri.top - ri.bottom) / 2);
            if (d < kc && d < 400) { kc = d; best = i; } } }
        o = best; cach = 'gần nút Chào giá';
      }
      if (!o) return {co: false, so_o: ins.length};
      o.setAttribute('data-toolbid-gia', '1');
      return {co: true, cach, khoa: !!(o.disabled || o.readOnly), ph: o.placeholder || ''};
    }"""

    def _o_gia(self):
        """Ô nhập giá ĐANG HIỆN (bỏ qua bản sao ẩn), tìm cả trong khung con. Trả về locator hoặc báo lỗi rõ bước nào hỏng."""
        for fr in [self.page.main_frame] + [f for f in self.page.frames if f != self.page.main_frame]:
            try:
                r = fr.evaluate(self._JS_TIM_O)
            except Exception:
                continue
            if r and r.get("co"):
                if r.get("khoa"):
                    raise RuntimeError("Ô nhập giá đang bị khóa (trang chưa cho chào giá)")
                return fr.locator("[data-toolbid-gia]").first
        raise RuntimeError("Không tìm thấy ô nhập giá đang hiện trên tab Chào giá (cửa sổ muasamcong bị thu nhỏ, đang ở tab khác, hay có hộp thoại che?)")

    def co_o_gia(self):
        """Có ô nhập giá dùng được, hoặc đang có hộp thoại che (việc của người dùng, không phải trang hỏng)."""
        if self.hop_thoai():
            return True
        try:
            self._o_gia()
            return True
        except RuntimeError:
            return False

    def dien_gia(self, gia):
        """Gõ giá và nhấn Enter để hệ thống kiểm tra đơn giá – CHƯA bấm Chào giá (dùng để điền sẵn trước giờ chốt).
        Thời hạn ngắn: không để một lần thử treo 30 giây mặc định của Playwright (lỡ giờ chốt)."""
        o = self._o_gia()
        try:
            o.fill("", timeout=2000)
            o.fill(str(gia), timeout=2000)
        except Exception as e:
            raise RuntimeError("Không điền được ô giá: " + str(e).splitlines()[0][:120])
        try:
            o.press("Enter", timeout=1000)
        except Exception as e:
            raise RuntimeError("Không nhấn được Enter ở ô giá: " + str(e).splitlines()[0][:120])
        self.page.wait_for_timeout(self.cfg.get("cho_sau_enter_ms", 60))

    # Trang báo giá mới là biết ngay: theo dõi thay đổi trên trang thay vì ngủ rồi mới đọc lại.
    _JS_DOI = r"""() => {
      const w = window;
      if (!w.__tbDoi || w.__tbDoi.goc !== document.body) {
        const d = w.__tbDoi = {goc: document.body, ban: true, ky: null};
        new MutationObserver(() => { d.ban = true; }).observe(document.body, {subtree: true, childList: true, characterData: true});
      }
      const d = w.__tbDoi;
      if (!d.ban) return false;
      d.ban = false;
      const ky = (document.body.textContent.match(/(Giá thấp nhất hiện tại|Giá của bạn hiện tại|Hạng)\s*:?\s*[\d.,_]+/g) || []).join('|');
      if (ky === d.ky) return false;
      d.ky = ky; return true;
    }"""

    def cho_doi(self, giay):
        """Chờ tối đa chừng đó giây; giá thấp nhất, giá của mình hoặc hạng trên trang đổi thì trả về True ngay."""
        try:
            self.page.wait_for_function(self._JS_DOI, timeout=max(1, giay * 1000), polling=8)
            return True
        except PlaywrightTimeout:
            return False

    _JS_DAT_O = r"""() => {
      const o = document.querySelector('[data-toolbid-gia]');
      if (!o || o.disabled || o.readOnly) return false;
      o.focus(); o.select(); return document.activeElement === o;
    }"""
    # Sau Enter: chờ trang nhận số (đổi sang dạng 813.966.000,0) và nút Chào giá không bị che, rồi trả về toạ độ nút.
    _JS_SAN_BAM = r"""([gia, ma, cho]) => new Promise(xong => {
      const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden'; };
      const dungGoi = () => {
        if (!ma) return true;
        const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        for (let n; (n = w.nextNode());) if (n.data.includes(ma) && vis(n.parentElement) && !/^(SCRIPT|STYLE)$/.test(n.parentElement.tagName)) return true;
        return (document.body.innerText || '').includes(ma);
      };
      const t0 = performance.now();
      const xem = () => {
        const qua = performance.now() - t0, o = document.querySelector('[data-toolbid-gia]');
        const chu = o ? o.value : '', so = chu.replace(/,\d+$/, '').replace(/\D/g, '');
        const nhan = so === gia && (/[.,]/.test(chu) || qua >= cho);
        let b = null, che = true, r;
        if (o && nhan) {
          const ro = o.getBoundingClientRect();
          const kc = x => { const q = x.getBoundingClientRect(); return Math.hypot(q.left - ro.right, (q.top + q.bottom - ro.top - ro.bottom) / 2); };
          b = [...document.querySelectorAll('button')].filter(x => x.textContent.trim() === 'Chào giá' && !x.disabled && vis(x)).sort((x, y) => kc(x) - kc(y))[0];
          if (b) { r = b.getBoundingClientRect();
            if (r.top < 0 || r.bottom > innerHeight || r.left < 0 || r.right > innerWidth) { b.scrollIntoView({block: 'center'}); r = b.getBoundingClientRect(); }
            const tren = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); che = !(tren && b.contains(tren)); }
        }
        if (b && !che) return xong({ok: true, x: r.left + r.width / 2, y: r.top + r.height / 2, dung_goi: dungGoi()});
        if (qua > 350) return xong({ok: false, gia_o: so, che});
        setTimeout(xem, 4);
      };
      xem();
    })"""

    def _dien_nhanh(self, gia):
        """Điền giá, Enter, đo nút Chào giá với ít lượt trao đổi với trang nhất. Trả về toạ độ nút, hoặc None để đi đường thường."""
        try:
            r = self.page.main_frame.evaluate(self._JS_TIM_O)
            if not r.get("co") or r.get("khoa") or not self.page.evaluate(self._JS_DAT_O):
                return None
            self.page.keyboard.insert_text(str(gia))
            self.page.keyboard.press("Enter")
            cb = self.page.evaluate(self._JS_SAN_BAM, [str(gia), self.ma_goi, self.cfg.get("cho_sau_enter_ms", 60)])
        except Exception:
            return None
        if not cb.get("ok"):
            return None
        if not cb["dung_goi"]:
            raise HopThoaiLa(f"Tab muasamcong không còn ở gói {self.ma_goi}: không bấm")
        return cb

    def bam_chao(self, gia=None, cho_ms=4000, cb_san=None):
        """Bấm 'Chào giá' với giá đã điền, xử lý hộp xác nhận, chờ thông báo thành công, bấm 'Đóng'.
        cb_san: toạ độ nút vừa đo xong (không có hộp thoại nào đang mở) thì bấm luôn.
        Trả về số giây từ lúc bấm tới lúc thành công. Không bấm lặp khi đang có hộp thoại chưa nhận ra."""
        # Hộp thoại còn mở từ lần trước: xử lý nó thay vì bấm Chào giá lần nữa (tránh chào lặp).
        kq = self.xu_ly_hop_thoai(gia) if gia and not cb_san else None
        if kq and kq[0] == "la":
            raise HopThoaiLa(kq[1])
        t0 = time.monotonic()
        if cb_san:
            self.page.mouse.click(cb_san["x"], cb_san["y"])
        elif not (kq and kq[0] in ("ok", "da_xac_nhan")):
            cb = self.chuan_bi_bam(False)
            if cb and cb.get("ok") and not cb.get("che"):
                self.page.mouse.click(cb["x"], cb["y"])      # nút Chào giá cạnh ô nhập giá, không phải tab "Chào giá"
            else:
                try:
                    self.page.get_by_role("button", name="Chào giá", exact=True).last.click(timeout=2000)
                except Exception as e:
                    che = (cb or {}).get("che_boi") or ""
                    raise RuntimeError("Không bấm được nút Chào giá" + (f" (bị che bởi: {che})" if che else "") + ": " + str(e).splitlines()[0][:80])
        da_hoi = [0.0] if kq and kq[0] == "da_xac_nhan" else []
        while True:
            # Vừa bấm "Có" thì hộp cần chút thời gian mới biến mất: đừng bấm chồng lên lần nữa.
            vua_bam = bool(da_hoi) and time.monotonic() - t0 - da_hoi[-1] < 0.25
            h = self._cho_hop(gia, 0.05 if vua_bam else 0.2)
            if h == "xong" or (not h and self.da_chao_thanh_cong(gia)):
                break
            if h and vua_bam and "thành công" not in h["text"].lower():
                time.sleep(0.008)
                continue
            kq = self.xu_ly_hop_thoai(gia, h) if gia and h else None
            if kq:
                if kq[0] == "ok":
                    break
                if kq[0] == "la":
                    raise HopThoaiLa(kq[1])
                if kq[0] == "da_dong":
                    raise RuntimeError("Hệ thống báo: " + kq[1])
                if kq[0] == "da_xac_nhan":
                    da_hoi.append(time.monotonic() - t0)
                    if len(da_hoi) > 3:
                        raise RuntimeError("Hộp xác nhận cứ hiện lại sau khi bấm đồng ý: " + kq[1])
            if time.monotonic() - t0 > cho_ms / 1000:
                loi = self.thong_bao_hien_tai()
                raise RuntimeError("Không thấy thông báo 'chào giá thành công'" + (f": {loi}" if loi else " – hệ thống có thể đã từ chối giá"))
        tre = time.monotonic() - t0
        self.dong_hop_thanh_cong()          # hộp hiện muộn hơn thì Tool Bid đóng ở nhịp sau, không đứng chờ
        self.xac_nhan_da_thay = bool(da_hoi)
        return tre

    def chao_gia(self, gia):
        h = self.hop_thoai()
        if h and "thành công" in h["text"].lower():
            self._bam_nut_hop(next((n for n in h["nut"] if n in self._NUT_DONG), "Đóng"), h)      # lời chúc mừng của lần chào trước
        elif h:
            kq = self.xu_ly_hop_thoai(gia, h)         # hộp còn mở từ lần bấm trước
            if kq and kq[0] == "la":
                raise HopThoaiLa(kq[1])
            if kq and kq[0] == "da_xac_nhan":
                return self.bam_chao(gia)
        cb = self._dien_nhanh(gia)
        if cb:
            return self.bam_chao(gia, cb_san=cb)
        self.kiem_tra_goi()
        self.dien_gia(gia)
        self.kiem_tra_goi()                           # tab có thể đổi gói đúng lúc đang điền
        return self.bam_chao(gia)

    # ---- bấm nhanh cho Chốt giây cuối: đo sẵn vị trí nút, tới giờ chỉ gửi 1 cú click chuột (vài ms) ----
    _JS_CHUAN_BI = """(dong) => {
      const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
      const nut = t => [...document.querySelectorAll('button')].filter(b => b.innerText.trim() === t && vis(b) && !b.disabled);
      const da_xong = document.body.innerText.includes('chào giá thành công');
      if (dong && !da_xong) for (const b of nut('Đóng')) b.click();
      const inp = [...document.querySelectorAll('[data-toolbid-gia],input')].find(i => (i.hasAttribute('data-toolbid-gia') || /(chào giá|giá chào) tại đây/i.test(i.placeholder || '')) && vis(i));
      // Có thể có nhiều chữ "Chào giá" (tab, tiêu đề): chọn nút gần ô nhập giá nhất.
      const ds = nut('Chào giá'), ri = inp ? inp.getBoundingClientRect() : null;
      const kc = b => { if (!ri) return 0; const r = b.getBoundingClientRect(); return Math.hypot(r.left - ri.right, (r.top + r.bottom - ri.top - ri.bottom) / 2); };
      const btn = ds.sort((a, b) => kc(a) - kc(b))[0];
      const gia_o = inp ? inp.value.replace(/,\\d+$/, '').replace(/\\D/g, '') : '';
      if (!btn) return {ok: false, gia_o, da_xong, ly_do: 'không thấy nút Chào giá'};
      let r = btn.getBoundingClientRect();
      if (r.top < 0 || r.bottom > innerHeight || r.left < 0 || r.right > innerWidth) { btn.scrollIntoView({block: 'center'}); r = btn.getBoundingClientRect(); }
      const x = r.left + r.width / 2, y = r.top + r.height / 2, top = document.elementFromPoint(x, y);
      const che = !(top && (top === btn || btn.contains(top)));
      const che_boi = che && top ? (top.tagName.toLowerCase() + (typeof top.className === 'string' && top.className ? '.' + top.className.trim().split(/\\s+/).slice(0, 3).join('.') : '') + ((top.innerText || '').trim() ? ' "' + top.innerText.trim().replace(/\\s+/g, ' ').slice(0, 60) + '"' : '')) : '';
      return {ok: true, x, y, che, che_boi, gia_o,
              da_xong};
    }"""

    def chuan_bi_bam(self, dong_hop_thoai=True):
        """Đóng hộp thoại cũ (nếu có), đo toạ độ nút 'Chào giá', đọc giá đang nằm trong ô nhập."""
        return self.page.evaluate(self._JS_CHUAN_BI, dong_hop_thoai)

    def bam_nhanh(self, cb):
        """Bấm đúng toạ độ đã đo (sự kiện chuột thật qua CDP, không chờ kiểm tra như locator.click)."""
        if cb and cb.get("ok") and not cb.get("che"):
            self.page.mouse.click(cb["x"], cb["y"])
        elif cb and cb.get("che"):
            return            # nút đang bị hộp thoại che: để vòng chốt xử lý hộp, không chờ 1 giây ở đây
        else:
            self.page.get_by_role("button", name="Chào giá", exact=True).first.click(timeout=1000)

    # Hộp thoại / lớp phủ đang mở trên trang: đọc nội dung và nhãn nút (không bấm gì).
    _JS_HOP = r"""() => {
      const N = t => (t || '').normalize('NFC').replace(/[\u00a0\u200b\u2007\u202f]/g, ' ').replace(/\s+/g, ' ').trim();
      const vis = e => { const r = e.getBoundingClientRect(), st = getComputedStyle(e);
                         return r.width > 2 && r.height > 2 && st.visibility !== 'hidden' && st.display !== 'none' && +st.opacity !== 0; };
      // Nút nhận theo CHỮ, không theo thẻ: phần tử trong cùng có đúng chữ "Có", "Không", "Đồng ý"... (button, a, div, span đều được)
      const NHAN = new Set(['có', 'không', 'đồng ý', 'xác nhận', 'ok', 'hủy', 'huỷ', 'đóng', 'close', 'cancel', 'tiếp tục', 'chào giá', 'đồng ý chào giá', 'xác nhận chào giá', 'thoát', '×']);
      const laNut = e => { const t = N(e.textContent).toLowerCase(); if (!NHAN.has(t)) return false;
                           for (const c of e.children) if (N(c.textContent).toLowerCase() === t) return false; return vis(e); };
      // Đi theo chữ thay vì mọi phần tử: trang thật rất nhiều phần tử, quét hết mỗi lần làm chậm lượt chào.
      const nutTrong = root => { const out = new Set(), w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
        for (let n; (n = w.nextNode());) { if (n.data.length > 60) continue; const t = N(n.data); if (!t || t.length > 20) continue;
          for (let e = n.parentElement, i = 0; e && e !== root && i < 3; e = e.parentElement, i++) { if (e.childElementCount > 3 || e.textContent.length > 60) break; if (laNut(e)) { out.add(e); break; } } }
        return [...out]; };
      const chuRieng = h => { let t = N(h.innerText); for (const x of nutTrong(h)) { const l = N(x.textContent); t = t.split(l).join(' '); } return N(t); };
      const noi = e => { for (let x = e; x && x !== document.body; x = x.parentElement) { const st = getComputedStyle(x);
                           if (st.position === 'fixed' || /dialog/.test(x.getAttribute('role') || '') || x.getAttribute('aria-modal') === 'true') return true; } return false; };
      const ung = new Set();
      for (const b of nutTrong(document.body)) {
        if (!noi(b)) continue;                              // chỉ khối nổi: không nhầm khung Chào giá của trang
        for (let x = b.parentElement, i = 0; x && x !== document.body && i < 10; x = x.parentElement, i++)
          if (chuRieng(x).length > 15) { ung.add(x); break; }
      }
      const ds = [...ung].filter(h => vis(h) && !h.querySelector('input[placeholder]'))
                 .filter(h => /xác nhận|chắc chắn|thành công|thông báo|lỗi|không hợp lệ|phải|giá/i.test(chuRieng(h)));
      if (!ds.length) return null;
      const area = e => { const r = e.getBoundingClientRect(); return r.width * r.height; };
      const h = ds.sort((x, y) => area(x) - area(y))[0];
      const nut = [], toa = {}, che = [];
      for (const x of nutTrong(h)) { const t = N(x.textContent); if (toa[t]) continue;
        nut.push(t); const r = x.getBoundingClientRect(); toa[t] = [r.left + r.width / 2, r.top + r.height / 2];
        const tren = document.elementFromPoint(...toa[t]); if (!tren || !(x.contains(tren) || tren.contains(x) && h.contains(tren))) che.push(t); }
      const html = h.outerHTML.replace(/\s+/g, ' ').replace(/<(svg|path)[^>]*>.*?<\/\1>/g, '').slice(0, 600);
      return {text: chuRieng(h).slice(0, 300), nut, toa, che, html};
    }"""
    ma_goi = ""               # mã TBMT của phiên bot đang chạy; tab chuyển sang gói khác thì không bấm
    tu_bam_co = True          # Cài đặt "Tự bấm Có khi muasamcong hỏi xác nhận chào giá" (Tool Bid gán)
    _NUT_DONG_Y = ("Đồng ý", "Xác nhận", "Có", "OK", "Ok", "Chào giá", "Tiếp tục", "Đồng ý chào giá", "Xác nhận chào giá")
    _NUT_DONG = ("Đóng", "Close", "×", "x", "Thoát")

    def kiem_tra_goi(self):
        """Tab vẫn đang mở đúng gói của phiên (tránh chào giá gói cũ vào gói mới)."""
        if not self.ma_goi:
            return
        try:
            ok = self.page.evaluate("ma => (document.body.innerText || '').includes(ma)", self.ma_goi)
        except Exception:
            ok = True
        if not ok:
            raise HopThoaiLa(f"Tab muasamcong không còn ở gói {self.ma_goi}: không bấm")

    def hop_thoai(self):
        try:
            return self.page.evaluate(self._JS_HOP)
        except Exception:
            return None

    def _cho_hop(self, gia, giay):
        """Chờ hộp thoại hiện (nút đã bấm được) hoặc "Giá của bạn hiện tại" thành đúng giá vừa chào. Trả về hộp, "xong", hoặc None."""
        js = r"""([gia, ms]) => new Promise(tra => {
          const hop = """ + self._JS_HOP + r""";
          const t0 = performance.now(); let ob = null, hen = 0, het = false;
          const dung = v => { het = true; ob.disconnect(); clearInterval(hen); tra(v); };
          const xem = () => {
            if (het) return;
            const h = hop(); if (h && (!h.che.length || performance.now() - t0 > ms * .7)) return dung(h);
            const m = gia && document.body.textContent.match(/Giá của bạn hiện tại\s*:?\s*([\d.]+)(?:,\d+)?\s*VND/);
            if (m && m[1].replace(/\D/g, '') === gia) return dung('xong');
            if (performance.now() - t0 > ms) dung(null);
          };
          ob = new MutationObserver(xem); ob.observe(document.body, {subtree: true, childList: true, attributes: true, characterData: true});
          hen = setInterval(xem, 12); xem();
        })"""
        try:
            return self.page.evaluate(js, [str(gia) if gia else "", giay * 1000])
        except Exception:
            time.sleep(0.01)
            return None

    def dong_hop_thanh_cong(self):
        """Đóng hộp chúc mừng chào giá thành công nếu đang mở (bấm thẳng nút Đóng, không chờ hiệu ứng)."""
        h = self.hop_thoai()
        if h and "chào giá thành công" in unicodedata.normalize("NFC", h["text"]).lower():
            nhan = next((n for n in h["nut"] if unicodedata.normalize("NFC", n) in self._NUT_DONG), None)
            if nhan:
                self._bam_nut_hop(nhan, h)

    def _bam_nut_hop(self, nhan, h=None):
        if h and h.get("toa", {}).get(nhan):
            x, y = h["toa"][nhan]
            self.page.mouse.click(x, y)
            return
        self._bam_nut_hop_cu(nhan)

    def _bam_nut_hop_cu(self, nhan):
        self.page.evaluate(r"""(nhan) => {
          const vis = e => { const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2; };
          const b = [...document.querySelectorAll('button,[role=button],a.btn')].filter(vis).reverse()
                      .find(x => (x.innerText || x.getAttribute('aria-label') || '').trim() === nhan);
          if (b) b.click(); return !!b; }""", nhan)

    @staticmethod
    def _so_trong(text):
        out = set()
        for m in re.finditer(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d{6,}(?:,\d+)?", text or ""):
            out.add(int(re.sub(r",\d+$", "", m.group(0)).replace(".", "")))
        return out

    def xu_ly_hop_thoai(self, gia, h=None):
        """Có hộp thoại đang mở thì xử lý theo nội dung. Trả về:
          None            – không có hộp
          ("ok", text)    – thông báo chào giá thành công
          ("da_xac_nhan", text) – hộp hỏi xác nhận chào giá ĐÚNG giá bot định chào: đã bấm nút đồng ý
          ("da_dong", text)     – hộp thông báo chỉ có nút Đóng (vd lỗi): đã ghi lại rồi bấm Đóng
          ("la", text)    – hộp không nhận ra / giá trong hộp khác giá định chào: KHÔNG bấm gì"""
        h = h or self.hop_thoai()
        if not h:
            return None
        text, nut = unicodedata.normalize("NFC", h["text"]), [unicodedata.normalize("NFC", n) for n in h["nut"]]
        h["toa"] = {unicodedata.normalize("NFC", k): v for k, v in h.get("toa", {}).items()}
        mo_ta = f"{text} | nút: {', '.join(nut)}"
        if "thành công" in text.lower():
            so = {x for x in self._so_trong(text) if x > 999_999}
            if gia and so and gia not in so:              # lời chúc mừng của lần chào trước: đóng, không tính cho giá này
                dong = next((n for n in nut if n in self._NUT_DONG), None)
                if dong:
                    self._bam_nut_hop(dong, h)
                return None
            return ("ok", mo_ta)
        dy = {x.lower() for x in self._NUT_DONG_Y}
        dong_y = [n for n in nut if n.lower() in dy]
        cam = re.search(r"nộp|ký số|xóa|xoá|rút|thu hồi|đăng xuất|hủy phiên|huỷ phiên|hủy chào|huỷ chào", text, re.I)
        hoi_chao = re.search(r"xác nhận chào giá|chắc chắn[^?]{0,40}chào giá", text, re.I)
        if hoi_chao and dong_y and not cam:
            if gia in self._so_trong(text) and not self.tu_bam_co:
                raise HopThoaiLa("Đang chờ bạn tự bấm Có (đã tắt tự bấm Có): " + mo_ta)
            if gia in self._so_trong(text):
                self.kiem_tra_goi()
                self._bam_nut_hop(dong_y[0], h)       # vd nút "Có" (so khớp chính xác, không dính "Không")
                return ("da_xac_nhan", mo_ta)
            khong = next((n for n in nut if n.lower() in ("không", "hủy", "huỷ", "cancel")), None)
            if khong:
                self._bam_nut_hop(khong, h)            # giá trong hộp khác giá định chào: bấm Không
            raise HopThoaiLa(f"Giá trong hộp xác nhận khác giá định chào {gia:,} đ – đã bấm {khong or 'không gì'}: {mo_ta}".replace(",", "."))
        if not dong_y and any(n in self._NUT_DONG for n in nut):
            self._bam_nut_hop(next(n for n in nut if n in self._NUT_DONG), h)
            return ("da_dong", mo_ta)
        return ("la", mo_ta + " | html: " + h.get("html", "")[:400])

    def mo_hop_xac_nhan(self, gia, cb, cho=0.6):
        """Chốt giây cuối: bấm Chào giá SỚM để mở hộp "Bạn có xác nhận chào giá ...?" và chờ sẵn; tới giờ chỉ bấm "Có".
        Bấm "Chào giá" chưa gửi gì lên máy chủ – chỉ nút "Có" mới gửi. Trả về:
          ("san", [x, y], text) – hộp đúng giá đang mở, toạ độ nút Có
          ("da_chao", text)     – không có hộp mà đã chào luôn (trang không hỏi xác nhận)
          None                  – không mở được (tới giờ bấm như thường)"""
        if not self.tu_bam_co:
            return None
        self.bam_nhanh(cb)
        t0 = time.monotonic()
        while time.monotonic() - t0 < cho:
            if self.da_chao_thanh_cong():
                return ("da_chao", "")
            h = self.hop_thoai()
            if h:
                text = unicodedata.normalize("NFC", h["text"])
                h["nut"] = [unicodedata.normalize("NFC", n) for n in h["nut"]]
                h["toa"] = {unicodedata.normalize("NFC", k): v for k, v in h.get("toa", {}).items()}
                if re.search(r"xác nhận chào giá|chắc chắn[^?]{0,40}chào giá", text, re.I):
                    dy = {x.lower() for x in self._NUT_DONG_Y}
                    co = next((n for n in h["nut"] if n.lower() in dy), None)
                    if co and gia in self._so_trong(text):
                        self.kiem_tra_goi()
                        return ("san", h["toa"][co], text)
                    khong = next((n for n in h["nut"] if n.lower() in ("không", "hủy", "huỷ", "cancel")), None)
                    if khong:
                        self._bam_nut_hop(khong, h)
                    raise HopThoaiLa(f"Hộp xác nhận ghi giá khác {gia:,} đ – đã bấm {khong or 'không gì'}: {text}".replace(",", "."))
            time.sleep(0.01)
        return None

    def nut_co_dang_mo(self, gia):
        """Hộp xác nhận ĐÚNG giá còn mở thì trả về toạ độ nút Có lúc này (hộp có thể vừa dịch chỗ), không thì None."""
        h = self.hop_thoai()
        text = unicodedata.normalize("NFC", h["text"]) if h else ""
        if not re.search(r"xác nhận chào giá|chắc chắn[^?]{0,40}chào giá", text, re.I) or gia not in self._so_trong(text):
            return None
        dy = {x.lower() for x in self._NUT_DONG_Y}
        return next((v for k, v in h.get("toa", {}).items() if unicodedata.normalize("NFC", k).lower() in dy), None)

    def dong_hop_xac_nhan(self):
        """Bấm Không trên hộp xác nhận đang mở (giá trong hộp đã cũ)."""
        h = self.hop_thoai()
        nhan = next((n for n in (h or {}).get("nut", []) if unicodedata.normalize("NFC", n).lower() in ("không", "hủy", "huỷ", "cancel")), None)
        if nhan:
            self._bam_nut_hop(nhan, h)

    def bam_toa_do(self, xy):
        self.page.mouse.click(xy[0], xy[1])

    def xac_nhan_neu_co(self, gia=None):
        """Dùng trong vòng chốt: chỉ bấm khi hộp là xác nhận chào đúng giá. Trả về kết quả xu_ly_hop_thoai."""
        try:
            return self.xu_ly_hop_thoai(gia) if gia else None
        except HopThoaiLa as e:
            return ("la", str(e))
        except Exception:
            return None

    def thong_bao_hien_tai(self):
        """Chữ trong hộp thông báo đang mở (vd lý do hệ thống từ chối giá) để ghi nhật ký."""
        try:
            return self.page.evaluate(r"""() => { const m = [...document.querySelectorAll('[role=dialog],.modal,.ant-modal,.swal2-popup,[class*=modal],[class*=dialog]')]
              .find(e => e.getBoundingClientRect().height > 0 && (e.innerText || '').trim());
              return m ? m.innerText.replace(/\s+/g, ' ').trim().slice(0, 160) : ''; }""")
        except Exception:
            return ""

    def da_chao_thanh_cong(self, gia=None):
        """Trang đang hiện "chào giá thành công". Có gia: số tiền ngay sau câu đó phải đúng giá này (không nhầm lời báo của lần trước)."""
        sau = self.page.evaluate("() => { const t = document.body.innerText, i = t.indexOf('chào giá thành công'); return i < 0 ? null : t.slice(i, i + 120); }")
        if sau is None:
            return False
        so = [x for x in self._so_trong(sau) if x > 999_999]
        return not gia or not so or gia in so

    def dong_thong_bao(self):
        try:
            self.page.get_by_role("button", name="Đóng", exact=True).first.click(timeout=1500)
        except Exception:
            pass

    MAU_GIO_DONG = (r"(?:Thời điểm|Thời gian|Giờ)\s*(?:kết thúc|đóng thầu|đóng phiên|đóng)[^\d\n]{0,40}?"
                    r"(?:(\d{1,2}/\d{1,2}/\d{4})\s*-?\s*(\d{1,2}:\d{2}(?::\d{2})?)"
                    r"|(\d{1,2}:\d{2}(?::\d{2})?)\s*(?:,|-)?\s*(?:ngày\s*)?(\d{1,2}/\d{1,2}/\d{4})?)")

    def doc_gio_dong(self):
        """Tìm 'Thời điểm kết thúc/đóng ...' trên trang → epoch (giờ Việt Nam theo múi giờ máy) hoặc None."""
        try:
            text = self.page.locator("body").inner_text(timeout=2000)
        except Exception:
            return None
        return doc_gio_dong_text(text)


def doc_gio_dong_text(text, hom_nay=None):
    m = re.search(ManHinhMuaSamCong.MAU_GIO_DONG, text or "", re.I)
    if not m:
        return None
    ngay, gio = (m.group(1), m.group(2)) if m.group(2) else (m.group(4), m.group(3))
    return gio_sang_epoch(gio, ngay, hom_nay)


def gio_sang_epoch(gio, ngay=None, hom_nay=None):
    """'10:00:00' (+ '14/12/2026') → epoch theo múi giờ của máy. Không có ngày → hôm nay."""
    try:
        h = [int(x) for x in gio.strip().split(":")] + [0]
        if ngay:
            d, mth, y = [int(x) for x in ngay.split("/")]
        else:
            t = hom_nay or datetime.now()
            d, mth, y = t.day, t.month, t.year
        return datetime(y, mth, d, h[0], h[1], h[2]).timestamp()
    except Exception:
        return None


# ---------- vòng lặp chính ----------
def chay(cfg, cho_nguoi_dung=True):
    r = _E().Rules(**cfg["rules"])
    st = _E().State()
    log = GhiLog(cfg.get("file_log", "toolbid_log.csv"))
    chu_ky = cfg.get("chu_ky_doc_giay", 1.0)
    chu_ky_nuoc_rut = cfg.get("chu_ky_nuoc_rut_giay", 0.3)

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            cfg.get("thu_muc_profile", "./chrome-profile"),
            channel=cfg.get("trinh_duyet", "chrome"),
            headless=cfg.get("an_trinh_duyet", False))
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        if cfg.get("url"):
            page.goto(cfg["url"])
        if cho_nguoi_dung:
            input("\n>>> Đăng nhập & mở màn hình phiên chào giá, rồi nhấn Enter để bắt đầu...")
        mh = (ManHinhMuaSamCong(page, cfg) if cfg.get("kieu_man_hinh") == "muasamcong"
              else ManHinhPhien(page, cfg))
        gui_canh_bao(cfg, f"Bắt đầu theo dõi. Giá sàn {r.gia_san:,} – chế độ {r.che_do}")

        loi_lien_tiep = 0
        da_bao_san = False
        while True:
            try:
                s = mh.chup()
                loi_lien_tiep = 0
            except Exception as e:
                loi_lien_tiep += 1
                print(f"   ! lỗi đọc màn hình: {e}")
                if loi_lien_tiep == 5:
                    gui_canh_bao(cfg, "MẤT KẾT NỐI / KHÔNG ĐỌC ĐƯỢC MÀN HÌNH – vào xử lý tay ngay!")
                time.sleep(chu_ky)
                continue

            d = _E().quyet_dinh(s, r, st, time.monotonic())
            log.ghi(s, d)
            print(f"[{s.con_lai_giay:7.1f}s] thấp nhất={s.gia_thap_nhat} của tôi={s.gia_cua_toi} "
                  f"hạng={s.thu_hang} -> {d.hanh_dong} {d.gia or ''} ({d.ly_do})")

            if d.hanh_dong == "bid":
                try:
                    mh.chao_gia(d.gia)
                    st.so_lan_da_bid += 1
                    st.lan_bid_cuoi = time.monotonic()
                    if cfg.get("bao_moi_lan_bid", True):
                        gui_canh_bao(cfg, f"Đã chào {d.gia:,} (lần {st.so_lan_da_bid})")
                except Exception as e:
                    gui_canh_bao(cfg, f"CHÀO GIÁ LỖI {d.gia:,}: {e}")
            elif d.hanh_dong == "de_xuat":
                if not st.log or st.log[-1] != d.gia:
                    gui_canh_bao(cfg, f"Đề xuất chào {d.gia:,} – {d.ly_do}")
                    st.log.append(d.gia)
            elif d.hanh_dong == "dung":
                if s.con_lai_giay <= 0:
                    gui_canh_bao(cfg, f"Phiên kết thúc. Hạng {s.thu_hang}, giá của tôi {s.gia_cua_toi}")
                    break
                if not da_bao_san:
                    gui_canh_bao(cfg, f"Dừng giảm giá: {d.ly_do}")
                    da_bao_san = True

            gan_het = r.chot_cuoi_giay and s.con_lai_giay <= r.chot_cuoi_giay + 10
            time.sleep(chu_ky_nuoc_rut if gan_het else chu_ky)

        ctx.close()
    return s


if __name__ == "__main__":
    cfg_path = sys.argv[1] if len(sys.argv) > 1 else "config.json"
    chay(json.loads(Path(cfg_path).read_text(encoding="utf-8")))
