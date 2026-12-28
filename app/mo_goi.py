"""Tự tìm và mở gói chào giá trực tuyến trên muasamcong, trong cửa sổ Chrome của Tool Bid.

- mo(...):  từ mã TBMT → tìm gói → bấm "Chào giá" trên trang thông báo mời thầu → vào tab Chào giá.
- tim(...): tìm gói chào giá trực tuyến rút gọn theo từ khóa, lọc theo khu vực / giá trị rồi trả danh sách.

Hai việc này là generator: mỗi lần `yield s` là nhường luồng trình duyệt trong s giây, để Tool Bid vẫn nhận lệnh khác
(hủy, đóng cửa sổ, bật bot) và việc chờ người dùng đăng nhập không làm treo phần mềm.

Giới hạn cố ý:
- Người dùng tự đăng nhập, tự giải captcha, tự làm Đơn dự thầu và ký số. Gặp các bước đó thì dừng lại và báo.
- Không bao giờ bấm nút "Chào giá" cạnh ô nhập giá, "Tiếp theo", "Lưu", "Tạo mới" hay nút trong hộp thoại.
- Luôn mở tab mới, không điều hướng tab người dùng đang dùng. Mở xong không tự bật bot.
- Cửa sổ có thể chung với phiên khác cùng tài khoản: chỉ đi theo tab do chính tab này mở ra, và không bao giờ điều hướng
  hay đóng tab của gói đang có bot chạy.
"""
import json
import re
import time
import unicodedata
import urllib.parse
from datetime import datetime, timedelta, timezone

from bot import ManHinhMuaSamCong

CHO_NGUOI = 600          # giây chờ người dùng đăng nhập / trả lời hộp thoại
SO_TRANG_TOI_DA = 10     # số trang kết quả đọc cho một lần tìm
NHAN_RUT_GON = r"TBMT chào giá trực tuyến rút gọn|Simplified online quotation bid notice"
PORTLET = "egpportalcontractorselectionv2_WAR_egpportalcontractorselectionv2"
GIO_VN = timezone(timedelta(hours=7))


CON_NHIEU = 600       # còn hơn chừng này giây thì muasamcong lỗi cũng không cần tải lại dồn dập


class LoiMoGoi(Exception):
    """Không mở / tìm được gói. Nội dung hiện thẳng cho người dùng."""


def chuan_ma(ma):
    """'ib2600633120-00 ' → 'IB2600633120'; không phải mã TBMT → ''."""
    m = re.fullmatch(r"(IB\d{6,14})(?:-\d{1,2})?", re.sub(r"\s+", "", str(ma or "")).upper())
    return m.group(1) if m else ""


def bo_dau(s):
    s = unicodedata.normalize("NFD", str(s or "").lower().replace("đ", "d"))
    return re.sub(r"\s+", " ", "".join(c for c in s if unicodedata.category(c) != "Mn")).strip()


# ---------------- đọc trang (không bấm gì) ----------------
_VIS = """const vis = e => { const r = e.getBoundingClientRect(), st = getComputedStyle(e);
  return r.width > 1 && r.height > 1 && st.visibility !== 'hidden' && st.display !== 'none'; };
  const chu = e => (e.innerText || '').replace(/\\s+/g, ' ').trim();"""

_JS_TRANG = "(ma) => {" + _VIS + r"""
  const t = document.body ? document.body.innerText || '' : '';
  const nut = [...document.querySelectorAll('button,a,[role=button]')].filter(vis);
  return { co_ma: new RegExp(ma + '(?!\\d)').test(t),
    mat_khau: [...document.querySelectorAll('input[type=password]')].some(vis),
    captcha: [...document.querySelectorAll('iframe[src*="recaptcha"][src*="bframe"],iframe[src*="hcaptcha"][src*="challenge"]')]
      .some(e => { const r = e.getBoundingClientRect(); return vis(e) && r.top > -50 && r.width > 150 && r.height > 150; }),
    nut_dang_nhap: nut.some(e => /^(Đăng nhập|Login|Sign in)$/i.test(chu(e))),
    da_dang_nhap: /\bvn\d{9,10}(-\d+)?\b/i.test(t),
    cac_buoc: /Đơn dự thầu/.test(t) && /Xác định trọng số/.test(t),
    loi_may_chu: t.length < 1500 && !/Đơn dự thầu/.test(t) && /\b50[0-4]\b|bad gateway|service unavailable|gateway time-?out|internal server error|hệ thống (đang )?(bận|quá tải|bảo trì|gián đoạn)|ERR_[A-Z_]+/i.test(document.title + ' ' + t),
    khong_co: /không tìm thấy|không có dữ liệu|không có kết quả|no data|no result/i.test(t),
    nut: [...new Set(nut.map(chu).filter(x => x && x.length < 40))].slice(0, 60) }; }"""

# Tab "Chào giá" trong dãy 3 bước. Chỉ nhận phần tử nằm chung khối với hai tab kia và khối đó KHÔNG có ô nhập nào,
# nên không thể nhầm sang nút "Chào giá" (gửi giá) cạnh ô nhập giá.
_JS_TAB = "() => {" + _VIS + r"""
  for (const e of document.body.querySelectorAll('*')) {
    if (chu(e) !== 'Chào giá' || !vis(e) || [...e.children].some(c => chu(c) === 'Chào giá')) continue;
    for (let x = e.parentElement, i = 0; x && x !== document.body && i < 6; x = x.parentElement, i++) {
      const t = chu(x);
      if (!/Đơn dự thầu/.test(t) || !/Xác định trọng số/.test(t)) continue;
      if (t.length > 200 || x.querySelector('input,textarea')) break;
      const k = e.closest('[aria-disabled=true],[disabled],[class*="disabled"]');
      if (k && x.contains(k)) return 'khoa';
      e.click(); return 'bam'; } }
  return ''; }"""

# Nút "Chào giá" trên trang chi tiết thông báo mời thầu (chỉ để vào màn hình chào giá).
_JS_NUT_VAO = "(bam) => {" + _VIS + r"""
  const o = [...document.querySelectorAll('input,textarea')].some(i => vis(i) && /(chào giá|giá chào) tại đây/i.test(i.placeholder || ''));
  if (o || /bidonlinefe/.test(location.pathname)) return false;      // đang ở màn hình nhập giá: tuyệt đối không bấm
  const ds = [...document.querySelectorAll('button,a,[role=button]')]
    .filter(e => vis(e) && !e.disabled && !e.closest('[role=dialog],[class*="modal"]') && /^(Tham gia chào giá|Chào giá)$/i.test(chu(e)));
  const b = ds.find(e => e.tagName === 'BUTTON') || ds[0];
  if (b && bam) b.click();
  return !!b; }"""

_JS_O_TIM = "() => {" + _VIS + r"""
  document.querySelectorAll('[data-toolbid-tim]').forEach(e => e.removeAttribute('data-toolbid-tim'));
  const o = [...document.querySelectorAll('input')].find(i => vis(i) && /từ kho|TBMT|keyword|ITB number/i.test(i.placeholder || ''));
  if (!o) return false;
  o.setAttribute('data-toolbid-tim', 'o');
  const ro = o.getBoundingClientRect(); let nut = null, kc = 1e9;
  for (const b of document.querySelectorAll('button,a,[role=button],input[type=submit]')) {
    if (!vis(b)) continue; const r = b.getBoundingClientRect();
    const d = Math.hypot(Math.max(0, r.left - ro.right), (r.top + r.bottom - ro.top - ro.bottom) / 2);
    if (r.left >= ro.left + ro.width / 2 && d < kc && d < 260) { kc = d; nut = b; } }
  if (nut) nut.setAttribute('data-toolbid-tim', 'nut');
  return true; }"""

# Các gói trên trang kết quả: mỗi thẻ là khối lớn nhất quanh một mã TBMT mà vẫn chỉ chứa một mã.
_JS_THE = "() => {" + _VIS + r"""
  const out = {}, ma_trong = t => new Set(t.match(/IB\d{6,14}/g) || []);
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); const la = [];
  while (w.nextNode()) if (/IB\d{6,14}/.test(w.currentNode.data)) la.push(w.currentNode.parentElement);
  document.querySelectorAll('a[href*="notifyNo=IB"]').forEach(a => la.push(a));
  for (const e of la) {
    if (!vis(e)) continue;
    let ma = (chu(e).match(/IB\d{6,14}/) || (e.href || '').match(/IB\d{6,14}/) || [])[0]; if (!ma) continue;
    let k = e, gan = null;                       // gan: liên kết gần mã nhất (thẻ có thể nằm cạnh menu, chân trang)
    while (k.parentElement && k.parentElement !== document.body) { const p = k.parentElement, s = ma_trong(p.innerText || '');
      if (s.size > 1 || (p.innerText || '').length > 2500 || p.querySelector('input:not([type=checkbox]),textarea,nav,header')) break; k = p;
      gan = gan || [...k.querySelectorAll('a')].find(x => vis(x) && chu(x).length > 10); }
    const text = (k.innerText || '').trim();
    if (text.replace(/\s+/g, ' ').length < ma.length + 20) continue;       // ô lọc ghi lại từ khóa, không phải kết quả
    const as = [...(k.matches('a') ? [k] : []), ...k.querySelectorAll('a')];
    const a = as.find(x => (x.href || '').includes(ma)) || gan;
    if (out[ma]) continue;
    document.querySelectorAll(`[data-toolbid-goi="${ma}"]`).forEach(x => x.removeAttribute('data-toolbid-goi'));
    (a || e).setAttribute('data-toolbid-goi', ma);
    out[ma] = {ma, text, ten: a ? chu(a) : '', url: a && (a.href || '').includes(ma) ? a.href : ''}; }
  return Object.values(out); }"""

_JS_TRANG_SAU = "() => {" + _VIS + r"""
  const ds = [...document.querySelectorAll('.btn-next,[aria-label*="next" i],[title="Next Page"],[class*="pagination"] [class*="next"],[class*="pagination"] button,[class*="pagination"] a')]
    .filter(e => vis(e) && (e.matches('.btn-next,[aria-label*="next" i],[title="Next Page"],[class*="next"]') || /^(>|›|»|Sau|Tiếp|Trang sau)$/.test(chu(e))));
  const b = ds[0];
  if (!b || b.disabled || b.getAttribute('aria-disabled') === 'true' || /disabled/.test(b.className + ' ' + (b.parentElement ? b.parentElement.className : ''))) return false;
  b.click(); return true; }"""


# ---------------- đọc kết quả tìm kiếm ----------------
def _dau(v):
    while isinstance(v, (list, tuple)):
        v = v[0] if v else None
    return v


def _so(v):
    v = _dau(v)
    try:
        return int(float(v)) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _gio(v):
    """Ngày giờ của muasamcong → 'YYYY-MM-DDTHH:MM' theo giờ Việt Nam, hoặc ''."""
    v = _dau(v)
    try:
        if isinstance(v, (int, float)):
            return datetime.fromtimestamp(v / 1000, GIO_VN).strftime("%Y-%m-%dT%H:%M")
        d = datetime.fromisoformat(re.sub(r"\.\d+", "", str(v)).replace("Z", "+00:00"))
        return (d.astimezone(GIO_VN) if d.tzinfo else d).strftime("%Y-%m-%dT%H:%M")
    except (TypeError, ValueError, OSError):
        return ""


def doc_json(o):
    """Danh sách gói trong dữ liệu trang tìm kiếm tự tải về (tìm mọi danh sách có 'notifyNo')."""
    out = []

    def di(x):
        if isinstance(x, dict):
            ma = chuan_ma(x.get("notifyNo"))
            if ma:
                noi = [" ".join(str(l.get(k)) for k in ("districtName", "provName") if l.get(k))
                       for l in (x.get("locations") or []) if isinstance(l, dict)]
                out.append({"ma": ma, "ten": str(_dau(x.get("bidName")) or ""), "gia": _so(x.get("bidPrice")),
                            "noi": ", ".join(dict.fromkeys(n for n in noi if n)),
                            "ben_moi": str(x.get("procuringEntityName") or x.get("investorName") or ""),
                            "dong": _gio(x.get("bidCloseDate")), "url": _url_chi_tiet(x)})
                return
            for v in x.values():
                di(v)
        elif isinstance(x, list):
            for v in x:
                di(v)
    di(o)
    return out


def _url_chi_tiet(x):
    """Địa chỉ trang thông báo mời thầu, đúng dạng muasamcong tự tạo (đường dẫn tương đối)."""
    i = x.get("notifyId") or x.get("id")
    if not i:
        return ""
    q = [("p_p_id", PORTLET), ("p_p_lifecycle", 0), ("p_p_state", "normal"), ("p_p_mode", "view"),
         (f"_{PORTLET}_render", "detail-v2"), ("type", "es-notify-contractor"),
         ("stepCode", x.get("stepCode") or "reoffer-price-step-1"), ("id", i), ("notifyId", i)]
    q += [(k, "undefined") for k in ("inputResultId", "bidOpenId", "techReqId", "bidPreNotifyResultId", "bidPreOpenId")]
    q += [("processApply", x.get("processApply") or "LDT"), ("bidMode", _dau(x.get("bidMode")) or "1_MTHS"),
          ("notifyNo", x["notifyNo"]), ("planNo", x.get("planNo") or "undefined"), ("pno", "undefined"), ("step", "tbmt"),
          ("isInternet", 1), ("caseKHKQ", "undefined"), ("bidForm", x.get("bidForm") or "CGTTRG")]
    return "/web/guest/contractor-selection?" + urllib.parse.urlencode(q)


def doc_the(t):
    """Một thẻ kết quả đọc theo chữ trên trang (dùng khi không đọc được dữ liệu trang tải về)."""
    text = t["text"]
    gia = [int(re.sub(r"\D", "", m)) for m in re.findall(r"(\d{1,3}(?:[.,]\d{3}){2,})\s*(?:VND|VNĐ|đ|đồng)", text)]
    dong = ""
    for m in (re.search(r"(?:đóng thầu|kết thúc|đóng)[^\d]{0,60}(\d{1,2}:\d{2})[^\d]{0,12}(\d{2}/\d{2}/\d{4})", text, re.I),
              re.search(r"(?:đóng thầu|kết thúc|đóng)[^\d]{0,60}(\d{2}/\d{2}/\d{4})[^\d]{0,12}(\d{1,2}:\d{2})", text, re.I)):
        if m and not dong:
            a, b = m.groups()
            ngay, gio = (b, a) if "/" in b else (a, b)
            d, th, n = ngay.split("/")
            dong = f"{n}-{th}-{d}T{gio.zfill(5)}"

    def dong_chu(nhan):
        m = re.search(nhan + r"\s*:?\s*([^\n]+)", text, re.I)
        return m.group(1).strip()[:160] if m else ""
    ten = t.get("ten") or ""
    return {"ma": t["ma"], "ten": "" if ten == t["ma"] else ten, "gia": gia[0] if gia else None,
            "noi": dong_chu(r"Địa điểm(?: thực hiện gói thầu| thực hiện)?"), "ben_moi": dong_chu(r"(?:Bên mời thầu|Chủ đầu tư)"),
            "dong": dong, "url": t.get("url") or ""}


def khop(g, loc, bay_gio=None):
    """Gói có khớp khu vực / giá trị / còn hạn không. Trang không ghi thông tin nào thì giữ gói lại để người dùng tự xem."""
    noi = [n for n in (bo_dau(x) for x in re.split(r"[,;]", loc.get("khu_vuc") or "")) if n]
    if noi and g["noi"] and not any(n in bo_dau(g["noi"]) for n in noi):
        return False
    if g["gia"] is not None:
        if loc.get("gia_tu") and g["gia"] < loc["gia_tu"]:
            return False
        if loc.get("gia_den") and g["gia"] > loc["gia_den"]:
            return False
    if loc.get("con_han", True) and g["dong"]:
        return g["dong"] > (bay_gio or datetime.now(GIO_VN).strftime("%Y-%m-%dT%H:%M"))
    return True


# ---------------- các bước trên trình duyệt ----------------
class MoGoi:
    """w: ctx() → BrowserContext đang mở; bao(trang_thai, chu) → báo tiến độ; ghi(dòng) → tệp chẩn đoán."""

    def __init__(self, ctx, goc, bao, ghi, dua_len, dia_chi, dang_chay=lambda: ()):
        self.ctx, self.goc, self.bao, self.ghi = ctx, goc.rstrip("/"), bao, ghi
        self.dua_len, self.dia_chi = dua_len, dia_chi          # dia_chi: {mã: {"phien": url, "tbmt": url}}
        self.dang_chay = dang_chay                             # → mã các gói đang có bot chạy trong cửa sổ này
        self.tab_cua_minh = []
        self.tab_con = []                                      # tab do các tab của mình mở ra, theo thứ tự

    # ---- tiện ích ----
    def _trang(self, pg, ma="IB0"):
        try:
            return pg.evaluate(_JS_TRANG, ma)
        except Exception:
            return {}

    def _cung_trang(self, url):
        """Chỉ đi tới địa chỉ thuộc đúng máy chủ muasamcong."""
        a, b = urllib.parse.urlparse(url), urllib.parse.urlparse(self.goc)
        return a.scheme == b.scheme and a.netloc == b.netloc

    def _tab_moi(self):
        pg = self.ctx.new_page()
        self.tab_cua_minh.append(pg)
        pg.on("popup", self._them_tab_con)
        return pg

    def _them_tab_con(self, pg):
        self.tab_con.append(pg)
        pg.on("popup", self._them_tab_con)

    def _tab_vua_mo(self, tu):
        """Tab mới nhất do tab của mình mở ra kể từ mốc `tu`. Tab lạ (phiên khác, người dùng tự mở) không tính."""
        return next((p for p in reversed(self.tab_con[tu:]) if not p.is_closed()), None)

    def _co_bot(self, pg):
        return any(self.man_hinh(pg, ma) for ma in self.dang_chay())

    def _di(self, pg, url):
        url = urllib.parse.urljoin(self.goc + "/", url)
        if not self._cung_trang(url):
            raise LoiMoGoi("Địa chỉ gói không thuộc muasamcong, Tool Bid không mở.")
        if self._co_bot(pg):
            raise LoiMoGoi("Tab này đang có bot chạy, Tool Bid không chuyển trang.")
        for lan, han in enumerate((12000, 20000)):       # trang đứng im lần đầu thì tải lại một lần trước khi báo lỗi
            try:
                pg.goto(url, wait_until="commit", timeout=han)
                return
            except Exception as e:
                if "interrupted by another navigation" in str(e):
                    return
                if lan or "Timeout" not in str(e):
                    raise LoiMoGoi("Không mở được muasamcong: " + str(e).splitlines()[0][:120])

    def _dong_tab(self, pg):
        try:
            if not pg.is_closed() and not self._co_bot(pg):
                pg.close()
        except Exception:
            pass

    def _chan_doan(self, buoc, pg):
        """Ghi lại trang trông thế nào lúc hỏng, để chỉnh theo giao diện thật (chỉ lưu trên máy này)."""
        try:
            self.ghi(f"{buoc} | {urllib.parse.urlparse(pg.url).path} | nút: {' ; '.join(self._trang(pg).get('nut') or [])}")
        except Exception:
            pass

    def man_hinh(self, pg, ma):
        """True: tab đang ở màn hình Chào giá của ĐÚNG gói này; False: của gói khác; None: chưa ở màn hình đó."""
        try:
            ManHinhMuaSamCong(pg, {}).chup()
            return bool(self._trang(pg, ma)["co_ma"])
        except Exception:
            return None

    @staticmethod
    def _trang_trang(pg):
        try:
            return pg.evaluate("() => document.readyState === 'complete' && !(document.body && document.body.innerText.trim())")
        except Exception:
            return False

    def _cho_dang_nhap(self, pg):
        self.dua_len(pg)
        self.bao("can_ban", "Hãy đăng nhập tài khoản nhà thầu trong cửa sổ muasamcong (gồm captcha nếu có). Đăng nhập xong, Tool Bid tự làm tiếp.")
        han, yen = time.monotonic() + CHO_NGUOI, 0
        while time.monotonic() < han:
            yield 1.0
            if pg.is_closed():
                raise LoiMoGoi("Tab muasamcong đã bị đóng.")
            t = self._trang(pg)
            het = t and not t["mat_khau"] and not t["nut_dang_nhap"]
            yen = yen + 1 if het else 0                  # cửa sổ hẹp có thể ẩn tên tài khoản: chờ trang đứng yên vài giây
            if t and not t["mat_khau"] and any(self._trang(p).get("da_dang_nhap") for p in list(self.ctx.pages)) or yen >= 4:
                self.bao("dang", "Đã đăng nhập, đang mở tiếp…")
                return
        raise LoiMoGoi("Chờ đăng nhập quá lâu. Đăng nhập xong hãy bấm Tự mở gói lại.")

    def _cho_captcha(self, pg):
        """Captcha đang hiện: người dùng tự giải, Tool Bid chỉ chờ."""
        if not self._trang(pg).get("captcha"):
            return
        self.dua_len(pg)
        self.bao("can_ban", "muasamcong đang hỏi captcha. Bạn tự giải trong cửa sổ muasamcong, Tool Bid chờ rồi làm tiếp.")
        han = time.monotonic() + CHO_NGUOI
        while self._trang(pg).get("captcha"):
            if time.monotonic() > han:
                raise LoiMoGoi("Chờ giải captcha quá lâu.")
            yield 1.0
        self.bao("dang", "Đang làm tiếp…")

    # ---- tìm kiếm ----
    def _tim_kiem(self, pg, tu_khoa, rut_gon=True):
        """Mở trang chủ, chọn 'TBMT chào giá trực tuyến rút gọn', gõ từ khóa, bấm tìm. Trả về hàm đọc kết quả."""
        tra_loi = []
        pg.on("response", lambda r: tra_loi.append(r) if r.request.resource_type in ("xhr", "fetch") else None)
        co = False
        for url in ("/", "/web/guest/contractor-selection?render=search"):
            self._di(pg, url)
            han = time.monotonic() + 15
            while time.monotonic() < han and not co:
                yield 0.4
                yield from self._cho_captcha(pg)
                try:
                    co = pg.evaluate(_JS_O_TIM)
                except Exception:
                    co = False
            if co:
                break
        if not co:
            self._chan_doan("không thấy ô tìm kiếm", pg)
            raise LoiMoGoi("Không thấy ô tìm kiếm trên muasamcong. Chụp màn hình cửa sổ muasamcong gửi cho Claude để chỉnh.")
        yield 0.6                                      # trang vẽ xong rồi mới bấm
        if rut_gon:
            ds = pg.get_by_text(re.compile(rf"^\s*({NHAN_RUT_GON})\s*$", re.I))
            da_chon = False
            for i in range(min(ds.count(), 5)):
                if ds.nth(i).is_visible():
                    ds.nth(i).click(timeout=3000)
                    da_chon = True
                    break
            if not da_chon:
                self._chan_doan("không thấy lựa chọn TBMT chào giá trực tuyến rút gọn", pg)
                raise LoiMoGoi("Không thấy lựa chọn 'TBMT chào giá trực tuyến rút gọn' trên trang tìm kiếm của muasamcong.")
            yield 0.3
        if not pg.evaluate(_JS_O_TIM):                 # chọn xong trang có thể vẽ lại ô nhập
            raise LoiMoGoi("Ô tìm kiếm của muasamcong biến mất sau khi chọn loại gói. Hãy thử lại.")
        o = pg.locator('[data-toolbid-tim="o"]')
        o.fill(tu_khoa, timeout=3000)
        tra_loi.clear()
        nut = pg.locator('[data-toolbid-tim="nut"]')
        if nut.count():
            nut.first.click(timeout=3000)
        else:
            o.press("Enter", timeout=3000)

        da_doc = {}                                    # id(phản hồi) → các gói, để không tải lại nội dung mỗi nhịp

        def doc():
            """→ (các gói đọc được, trang đã trả lời chưa). Dữ liệu trang tải về đủ thông tin hơn chữ trên trang."""
            ds, co_tl = {}, False
            for r in list(tra_loi):
                try:
                    if "json" not in (r.headers.get("content-type") or ""):
                        continue
                    if r not in da_doc:
                        than = r.text()
                        da_doc[r] = (doc_json(json.loads(than)), "notifyNo" in than or "smart/search" in r.url)
                    for g in da_doc[r][0]:
                        ds.setdefault(g["ma"], dict(g))
                    co_tl = co_tl or da_doc[r][1]
                except Exception:
                    continue
            try:
                the = pg.evaluate(_JS_THE)
            except Exception:
                the = []
            for t in the:
                g = doc_the(t)
                if g["ma"] in ds:
                    ds[g["ma"]].update({k: v for k, v in g.items() if v and not ds[g["ma"]][k]})
                    if g["url"]:
                        ds[g["ma"]]["url"] = g["url"]          # đường dẫn trang tự đặt là chính xác nhất
                else:
                    ds[g["ma"]] = g
            return ds, co_tl or bool(self._trang(pg).get("khong_co"))
        doc.quen = tra_loi.clear                       # gọi trước khi sang trang kết quả khác
        return doc

    def _cho_ket_qua(self, pg, doc, xong, giay=25):
        """Chờ tới khi xong(ds) đúng, hoặc trang đã trả lời và ổn định 2 giây."""
        han, on_dinh, truoc = time.monotonic() + giay, None, None
        ds = {}
        while time.monotonic() < han:
            yield 0.4
            yield from self._cho_captcha(pg)
            ds, tl = doc()
            if xong(ds):
                break
            if tl:
                if truoc != len(ds):
                    truoc, on_dinh = len(ds), time.monotonic()
                elif time.monotonic() - on_dinh > 2:
                    break
        return ds

    # ---- mở gói ----
    def mo(self, ma):
        """Generator. Xong: trả về tab đang ở màn hình Chào giá, hoặc None nếu còn việc người dùng phải làm."""
        for pg in list(self.ctx.pages):
            if self.man_hinh(pg, ma):
                self.dua_len(pg)
                self.bao("xong", f"Gói {ma} đang mở sẵn ở tab Chào giá.")
                return pg
        dc = self.dia_chi.get(ma) or {}
        if dc.get("phien") and self._cung_trang(dc["phien"]):
            self.bao("dang", f"Đang mở lại gói {ma} (đã từng mở trên máy này)…")
            pg = self._tab_moi()
            for lan in range(2):
                self._di(pg, dc["phien"])
                kq = yield from self._vao_tab(pg, ma, thu=True)
                if kq != "dang_nhap":
                    break
                yield from self._cho_dang_nhap(pg)
            if kq == "xong":
                return self._mo_xong(pg, ma)
            if kq == "can_ban":
                return None
            self._dong_tab(pg)                          # địa chỉ cũ không dùng được nữa: tìm lại từ đầu
        pg = self._tab_moi()
        yield from self._mo_thong_bao(pg, ma, dc.get("tbmt"))
        return (yield from self._tu_thong_bao(pg, ma))

    def _mo_thong_bao(self, pg, ma, url):
        """Tới trang chi tiết thông báo mời thầu của gói."""
        if url and self._cung_trang(urllib.parse.urljoin(self.goc + "/", url)):
            self.bao("dang", f"Đang mở thông báo mời thầu {ma}…")
            self._di(pg, url)
            for _ in range(30):
                yield 0.4
                yield from self._cho_captcha(pg)
                if self._trang(pg, ma).get("co_ma"):
                    return
        g = None
        for rut_gon in (True, False):
            self.bao("dang", f"Đang tìm gói {ma} trên muasamcong…")
            doc = yield from self._tim_kiem(pg, ma, rut_gon)
            g = (yield from self._cho_ket_qua(pg, doc, lambda ds: ma in ds)).get(ma)
            if g:
                break
        if not g:
            self._chan_doan(f"không tìm thấy {ma}", pg)
            raise LoiMoGoi(f"Không tìm thấy gói {ma} trên muasamcong. Kiểm tra lại mã TBMT.")
        self.bao("dang", f"Đã tìm thấy {ma}, đang mở…")
        if g["url"]:
            self._di(pg, g["url"])
        else:
            truoc = len(self.tab_con)
            pg.locator(f'[data-toolbid-goi="{ma}"]').first.click(timeout=3000)
            yield 1.5
            self._tab_chi_tiet = self._tab_vua_mo(truoc)    # trang mở kết quả ở tab mới: đi tiếp ở tab đó
        yield 0.5

    def _tu_thong_bao(self, pg, ma):
        pg = self.__dict__.pop("_tab_chi_tiet", None) or pg
        da_hoi = False
        han = time.monotonic() + 20
        while True:
            yield 0.4
            yield from self._cho_captcha(pg)
            t = self._trang(pg, ma)
            try:
                co = t.get("co_ma") and pg.evaluate(_JS_NUT_VAO, False)
            except Exception:
                co = False
            if co:
                break
            if time.monotonic() < han and not t.get("mat_khau"):
                continue
            if not da_hoi and (t.get("mat_khau") or t.get("nut_dang_nhap")):
                da_hoi, url = True, pg.url               # chưa đăng nhập thì muasamcong không hiện nút Chào giá
                yield from self._cho_dang_nhap(pg)
                if self._cung_trang(url) and not t.get("mat_khau"):
                    self._di(pg, url)
                han = time.monotonic() + 20
                continue
            self.dua_len(pg)
            self._chan_doan(f"{ma}: trang thông báo không có nút Chào giá", pg)
            raise LoiMoGoi(f"Đã mở thông báo mời thầu {ma} nhưng không thấy nút Chào giá. muasamcong chỉ hiện nút này cho "
                           "tài khoản nhà thầu đã đăng nhập, khi gói đang trong thời gian chào giá.")
        if self._cung_trang(pg.url):
            self.dia_chi.setdefault(ma, {})["tbmt"] = pg.url
        self.bao("dang", f"Đang vào màn hình chào giá của {ma}…")
        truoc = len(self.tab_con)
        self._hop_cu = (ManHinhMuaSamCong(pg, {}).hop_thoai() or {}).get("text")   # khối nổi có sẵn, không phải câu hỏi mới
        pg.evaluate(_JS_NUT_VAO, True)
        for lan in range(2):
            kq = yield from self._vao_tab(pg, ma, truoc=truoc)
            if kq != "dang_nhap":
                break
            yield from self._cho_dang_nhap(self._dich)
        if kq == "xong":
            return self._mo_xong(self._dich, ma)
        if kq == "can_ban":
            return None
        self.dua_len(self._dich)
        self._chan_doan(f"{ma}: bấm Chào giá xong không vào được màn hình chào giá", self._dich)
        raise LoiMoGoi(f"Đã bấm Chào giá ở thông báo {ma} nhưng chưa vào được màn hình chào giá. Xem cửa sổ muasamcong.")

    def phuc_hoi(self, ma, pg, url, con_lai):
        """Bot đang chạy mà màn hình Chào giá hỏng (trắng trang, lỗi máy chủ, đứng hình, hết đăng nhập, tab bị đóng):
        tải lại, vào lại tab Chào giá của đúng gói, làm tới khi được. Trả về tab. con_lai() → số giây còn lại của phiên.
        Tab đã sang địa chỉ khác, hoặc đang ở bước khác của gói (người dùng có thể đang sửa trọng số) thì mở tab riêng, không giành tab đó."""
        duong = lambda u: urllib.parse.urlparse(u).path

        def tai_tai_cho(pg):
            if not pg or pg.is_closed():
                return False
            t = self._trang(pg)
            if pg.url.startswith(("chrome-error:", "about:blank")) or t.get("loi_may_chu"):
                return True
            return duong(pg.url) == duong(url) and not (t.get("cac_buoc") and self.man_hinh(pg, ma) is None)
        lan, rieng = 0, None
        while True:
            lan += 1
            if rieng and not rieng.is_closed():
                pg = rieng
            elif not tai_tai_cho(pg):
                pg = rieng = self._tab_moi()
            self.bao("dang", f"Đang tải lại trang chào giá{f' (lần {lan})' if lan > 1 else ''}…")
            kq = "hong"
            try:
                if not self._cung_trang(url) or self._co_bot(pg):
                    raise LoiMoGoi("không chuyển trang được ở tab này")
                pg.goto(url, wait_until="commit", timeout=max(2000, min(8000, con_lai() * 500)))
                kq = yield from self._vao_tab(pg, ma, thu=True, gap=lan)
            except LoiMoGoi as e:
                self.ghi(f"{ma}: tải lại lần {lan}: {e}")
            except Exception as e:
                self.ghi(f"{ma}: tải lại lần {lan}: {(str(e).splitlines() or [''])[0][:160]}")
            if kq == "xong":
                return pg
            if kq == "dang_nhap":
                yield from self._cho_dang_nhap(pg)       # tưởng đã đăng nhập mà trang vẫn đòi: cũng tải lại thưa dần như dưới
                if con_lai() <= CON_NHIEU:
                    continue
            # Còn nhiều giờ: tải lại thưa dần (3, 6, 9… tới 30 giây) để Chrome không chớp liên tục. Gần giờ đóng: thử dồn dập.
            yield min(3.0 * lan, 30.0) if con_lai() > CON_NHIEU else min(0.3 * lan, 5.0)

    def _vao_tab(self, pg, ma, thu=False, truoc=None, gap=0):
        """Chờ màn hình chào giá trực tuyến rồi chuyển sang tab Chào giá.
        → 'xong' | 'can_ban' (Đơn dự thầu / trọng số chưa xong, hoặc có hộp thoại) | 'dang_nhap' | 'hong'.
        gap: lần tải lại thứ mấy khi bot đang chạy (0: không phải). Cần vào lại nhanh; hỏng thì trả 'hong' để tải lại, không hỏi người dùng."""
        self._dich = pg
        han = time.monotonic() + (12 if gap else 25)
        het_trang = time.monotonic() + 3 * gap       # tải xong mà vẫn trắng: tải lại sớm, mỗi lần kiên nhẫn hơn vì mạng có thể chậm
        lan_bam, luc_bam, thay_buoc, mk, hoi, khac = 0, 0.0, None, 0, 0, 0
        while time.monotonic() < han:
            yield 0.1 if gap else 0.5
            if truoc is not None:                       # màn hình chào giá có thể mở ở tab mới
                self._dich = pg = self._tab_vua_mo(truoc) or pg
            if pg.is_closed():
                raise LoiMoGoi("Tab muasamcong đã bị đóng.")
            yield from self._cho_captcha(pg)
            mh = self.man_hinh(pg, ma)
            if mh:
                return "xong"
            khac = khac + 1 if mh is False else 0
            if khac >= (15 if gap else 4):                               # màn hình chào giá của gói KHÁC: không nhận nhầm
                return "hong"
            t = self._trang(pg, ma)
            if gap and (t.get("loi_may_chu") or time.monotonic() > het_trang and self._trang_trang(pg)):
                return "hong"
            mk = mk + 1 if t.get("mat_khau") else 0
            if mk >= (15 if gap else 4):                                 # trang đăng nhập đứng yên (không phải chuyển tiếp tự động)
                return "dang_nhap"
            hop = ManHinhMuaSamCong(pg, {}).hop_thoai()
            hoi = hoi + 1 if hop and hop["text"] and hop["text"] != getattr(self, "_hop_cu", None) else 0
            if hoi >= 4 and not thu:
                self.dua_len(pg)
                self.bao("can_ban", f"muasamcong đang hỏi: “{hop['text'][:160]}”. Bạn tự trả lời, rồi mở tab Chào giá. Tool Bid tự nhận ra gói.")
                return "can_ban"
            if not t.get("cac_buoc"):
                continue
            thay_buoc = thay_buoc or time.monotonic()
            if lan_bam < (6 if gap else 2) and time.monotonic() - thay_buoc > (0.2 if gap else 1) and time.monotonic() - luc_bam > (1.5 if gap else 5):
                lan_bam, luc_bam = lan_bam + 1, time.monotonic()
                try:
                    if pg.evaluate(_JS_TAB) == "khoa" and not gap:
                        lan_bam = 2
                except Exception:
                    pass
            if not gap and time.monotonic() - thay_buoc > 13 or (not gap and lan_bam == 2 and time.monotonic() - luc_bam > 4):
                if thu and not t.get("co_ma"):          # địa chỉ cũ mà trang không ghi mã gói: tìm lại cho chắc
                    return "hong"
                self.dua_len(pg)
                self._chan_doan(f"{ma}: chưa vào được tab Chào giá", pg)
                self.bao("can_ban", f"Đã mở gói {ma} nhưng chưa vào được tab Chào giá. Bạn làm xong Đơn dự thầu (ký số) và lưu "
                                    "trọng số đơn giá, rồi mở tab Chào giá. Tool Bid tự nhận ra gói.")
                return "can_ban"
        return "hong"

    def _mo_xong(self, pg, ma):
        for p in self.tab_cua_minh:                     # dọn tab tìm kiếm do Tool Bid tự mở
            if p is not pg and not p.is_closed():
                self._dong_tab(p)
        self.dua_len(pg)
        self.bao("xong", f"Đã vào tab Chào giá của gói {ma}. Bot chưa chạy: nhập giá sàn rồi bấm Bật bot.")
        return pg

    # ---- tìm gói mới ----
    def tim(self, loc, bao_ds):
        """Generator. loc: tu_khoa, khu_vuc, gia_tu, gia_den, con_han. bao_ds(các gói khớp, số gói đã đọc)."""
        pg = self._tab_moi()
        try:
            self.bao("dang", "Đang tìm gói chào giá trực tuyến trên muasamcong…")
            doc = yield from self._tim_kiem(pg, loc.get("tu_khoa") or "")
            tat_ca, het = {}, False
            for trang in range(1, SO_TRANG_TOI_DA + 1):
                truoc = set(tat_ca)
                ds = yield from self._cho_ket_qua(pg, doc, lambda ds: set(ds) - truoc)
                tat_ca.update(ds)
                if not set(tat_ca) - truoc:
                    het = True
                    break
                chon = [g for g in tat_ca.values() if khop(g, loc)]
                bao_ds(chon, len(tat_ca))
                self.bao("dang", f"Đã đọc {len(tat_ca)} gói ({trang} trang), {len(chon)} gói khớp…")
                doc.quen()
                yield 1.2                               # đọc từ tốn, không dồn dập máy chủ muasamcong
                if trang == SO_TRANG_TOI_DA or not pg.evaluate(_JS_TRANG_SAU):
                    het = trang < SO_TRANG_TOI_DA
                    break
            for g in tat_ca.values():
                if g["url"] and self._cung_trang(urllib.parse.urljoin(self.goc + "/", g["url"])):
                    self.dia_chi.setdefault(g["ma"], {}).setdefault("tbmt", g["url"])
            chon = [g for g in tat_ca.values() if khop(g, loc)]
            bao_ds(chon, len(tat_ca))
            if not tat_ca:
                self._chan_doan("tìm không ra gói nào", pg)
            self.bao("xong", f"Tìm thấy {len(chon)} gói khớp trong {len(tat_ca)} gói đã đọc."
                     + ("" if het else " Còn nhiều kết quả nữa: thêm từ khóa để thu hẹp."))
        finally:
            self._dong_tab(pg)
