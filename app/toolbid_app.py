"""Tool Bid – phần mềm tự động chào giá trực tuyến (bản có giao diện).

Cách chạy:  python toolbid_app.py
- Mở giao diện Tool Bid trong một cửa sổ riêng (Chrome chế độ ứng dụng).
- Nút "Hiện cửa sổ muasamcong" mở một cửa sổ Chrome RIÊNG do Tool Bid điều khiển.
- Người dùng tự đăng nhập, ký số, nhập trọng số, mở tab Chào giá; Tool Bid nhận gói và chạy bot.

Biến môi trường dùng khi thử nghiệm:
  TOOLBID_URL       trang mở khi bấm "Hiện cửa sổ muasamcong" (mặc định muasamcong)
  TOOLBID_HEADLESS  =1 chạy trình duyệt ẩn (kiểm thử tự động)
  TOOLBID_NO_UI     =1 không tự mở cửa sổ giao diện
  TOOLBID_PORT      cổng máy chủ nội bộ (mặc định 8765)
  TOOLBID_DATA      thư mục lưu dữ liệu
"""
import json
import math
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from engine import Rules, Snapshot, State, quyet_dinh
from bot import HopThoaiLa, ManHinhMuaSamCong, gio_sang_epoch
from dong_ho import DongHoMayChu
import hsdt
import mo_goi
import xac_nhan_giam
from license import License
import phan_tich_gia as PTG
import base64

VERSION = "1.6.0"
BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
UI_DIR = BASE / "ui"
DATA = Path(os.environ.get("TOOLBID_DATA") or
            (Path(os.environ.get("APPDATA", Path.home())) / "ToolBid"))
DATA.mkdir(parents=True, exist_ok=True)
(DATA / "nhat_ky").mkdir(exist_ok=True)
URL_MSC = os.environ.get("TOOLBID_URL", "https://muasamcong.mof.gov.vn")
HEADLESS = os.environ.get("TOOLBID_HEADLESS") == "1"
DEMO = os.environ.get("TOOLBID_DEMO") == "1"   # chạy thử trên trang giả lập: không cần bản quyền
LIC = License(str(DATA), VERSION)
# Cửa sổ muasamcong thường nằm sau cửa sổ Tool Bid: không cho Chrome "ru ngủ" trang nền (làm chậm đồng hồ, mạng).
CHROME_ARGS = ["--disable-background-timer-throttling", "--disable-renderer-backgrounding",
               "--disable-backgrounding-occluded-windows"]


def ban_quyen():
    if DEMO:
        return {"valid": True, "state": "chay_thu", "message": "Chế độ chạy thử trên trang giả lập", "demo": True}
    return LIC.status()


# ---------------- lưu trữ ----------------
def doc_json(name, default):
    p = DATA / name
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def ghi_json(name, obj):
    p = DATA / name
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


SETTINGS = doc_json("cai_dat.json", {"setup_done": False, "ma_ban_quyen": "", "ten_cong_ty": "",
                                     "telegram": {"bot_token": "", "chat_id": ""}})
SETTINGS.setdefault("tu_dong_y_giam_gia", True)
SETTINGS.setdefault("tu_bam_co", True)              # tự bấm "Có" khi muasamcong hỏi xác nhận chào giá
ManHinhMuaSamCong.tu_bam_co = bool(SETTINGS["tu_bam_co"])      # tự bấm Đồng ý trên hộp thoại xác nhận giảm giá
SETTINGS.setdefault("bat_buoc_phan_tich", False)   # file phân tích giá là tùy chọn
if not SETTINGS.get("pt_tuy_chon_141"):
    # Bản 1.2/1.3 lưu sẵn "bắt buộc" = True vào cai_dat.json: chuyển về tùy chọn một lần, người dùng tự bật lại nếu muốn.
    SETTINGS["bat_buoc_phan_tich"] = False
    SETTINGS["pt_tuy_chon_141"] = True
    ghi_json("cai_dat.json", SETTINGS)
(DATA / "phan_tich").mkdir(exist_ok=True)
HISTORY = doc_json("lich_su.json", [])

LOCK = threading.Lock()
STATE = {
    "version": VERSION, "browser": "dong",       # dong | dang_mo | mo
    "detected": None,                            # thông tin gói đọc từ tab Chào giá
    "hsdt": None,                                # màn hình Lập e-HSDT đang mở (chỉ đọc)
    "running": False, "mode": "tu_dong", "rules": None,
    "act": "", "why": "", "dot": "xam",
    "log": [], "result": None, "n_bid": 0, "n_vuot": 0,
    "checks": {}, "error": "",
    "phan_tich": None,      # kết quả đọc file Excel phân tích giá
    "viec": None,           # việc tự mở / tìm gói: {loai, ma, trang_thai: dang|can_ban|xong|loi, chu}
    "tim": None,            # kết quả tìm gói: {ds, da_doc}
    "lai": None,            # lãi dự kiến tại giá của bạn (khi bot chạy)
}


def cap_nhat(**kw):
    with LOCK:
        STATE.update(kw)


def ghi_log(dau, than, do=False):
    with LOCK:
        STATE["log"].insert(0, {"t": datetime.now().strftime("%H:%M:%S"), "h": dau, "b": than, "do": do})
        del STATE["log"][200:]


# ---------------- cảnh báo điện thoại ----------------
def canh_bao(noi_dung):
    tg = SETTINGS.get("telegram") or {}
    if not (tg.get("bot_token") and tg.get("chat_id")):
        return False
    def _send():
        for chat in str(tg["chat_id"]).replace(";", ",").split(","):
            try:
                data = urllib.parse.urlencode({"chat_id": chat.strip(), "text": "[Tool Bid] " + noi_dung}).encode()
                urllib.request.urlopen(f"https://api.telegram.org/bot{tg['bot_token']}/sendMessage", data, timeout=6)
            except Exception:
                pass
    threading.Thread(target=_send, daemon=True).start()
    return True


# ---------------- giữ máy không ngủ (Windows) ----------------
def giu_may_thuc(bat):
    if os.name != "nt":
        return True
    try:
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if bat else 0))
        return True
    except Exception:
        return False


# ---------------- luồng điều khiển trình duyệt ----------------
class BrowserWorker(threading.Thread):
    """Playwright chỉ dùng trong MỘT luồng: mọi lệnh đi qua hàng đợi."""

    def __init__(self):
        super().__init__(daemon=True)
        self.q = queue.Queue()
        self.ctx = None
        self.pw = None
        self.browser = None
        self.page = None
        self.rules = None
        self.st = None
        self.csv = None
        self.bao_san = False
        self.lan_vuot_truoc = None
        self.viec = None         # generator tự mở / tìm gói đang chạy (mo_goi.py)
        self.dia_chi = doc_json("goi_da_mo.json", {})     # mã TBMT → địa chỉ phiên chào giá / thông báo mời thầu
        self.ls_da_doc = {}      # localStorage đọc được gần nhất của từng trang, kể cả trang đã rời đi

    # --- tiện ích ---
    def _profile(self):
        return str(DATA / "chrome-profile")

    # --- giữ đăng nhập muasamcong giữa các lần mở Chrome ---
    # Phiên đăng nhập (Keycloak / JSESSIONID) là cookie phiên: Chrome xóa khi cửa sổ đóng, nên lần sau phải
    # đăng nhập lại (vướng captcha). Tool Bid lưu cookie + bộ nhớ trang của muasamcong mỗi ~5 giây và nạp lại khi mở.
    def _file_phien(self):
        return DATA / "phien_dang_nhap.json"

    def _luu_phien(self):
        if not self.ctx:
            return
        try:
            ss = {}
            for pg in self.ctx.pages:
                if pg.url.startswith(("http://", "https://")):
                    try:
                        goc = pg.evaluate("location.origin")
                        ss[goc] = pg.evaluate("Object.fromEntries(Object.entries(sessionStorage))")
                        self.ls_da_doc[goc] = pg.evaluate(
                            "Object.entries(localStorage).map(([name, value]) => ({name, value}))")
                    except Exception:
                        pass
            # Không dùng ctx.storage_state(): với các trang đã rời đi (vd trang đăng nhập), Playwright mở một tab tạm
            # để đọc localStorage rồi đóng lại, mỗi 5 giây một lần → màn hình Chrome chớp liên tục.
            st = {"cookies": self.ctx.cookies(),
                  "origins": [{"origin": g, "localStorage": v} for g, v in self.ls_da_doc.items() if v],
                  "session_storage": ss}
            f = self._file_phien()
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, f)
            self._luc_luu_phien = time.monotonic()
        except Exception:
            pass

    def _nap_phien(self):
        f = self._file_phien()
        if not f.exists():
            return
        try:
            st = json.loads(f.read_text(encoding="utf-8"))
            ck = [c for c in st.get("cookies", []) if not c.get("expires") or c["expires"] < 0 or c["expires"] > time.time()]
            if ck:
                self.ctx.add_cookies(ck)
            ls = {o["origin"]: {i["name"]: i["value"] for i in o.get("localStorage", [])} for o in st.get("origins", [])}
            ss = st.get("session_storage") or {}
            if ls or ss:
                self.ctx.add_init_script("""(d => { try {
                    const a = d.ls[location.origin], b = d.ss[location.origin];
                    if (a) for (const k in a) if (localStorage.getItem(k) === null) localStorage.setItem(k, a[k]);
                    if (b && !sessionStorage.getItem('__toolbid_nap')) { sessionStorage.setItem('__toolbid_nap', '1');
                        for (const k in b) if (sessionStorage.getItem(k) === null) sessionStorage.setItem(k, b[k]); }
                } catch (e) {} })(""" + json.dumps({"ls": ls, "ss": ss}) + ")")
        except Exception as e:
            ghi_log("Không nạp được phiên đăng nhập cũ", str(e).splitlines()[0][:160], True)

    def _dua_len_truoc(self, tab=None):
        """Đưa cửa sổ Chrome của Tool Bid lên trên cùng (bring_to_front chỉ chọn tab, không nổi cửa sổ trên Windows)."""
        pg = tab or (self.ctx.pages[-1] if self.ctx.pages else self.ctx.new_page())
        for p in ([] if tab else self.ctx.pages):
            if p.url.startswith(("http://", "https://", "file:")):
                pg = p
        pg.bring_to_front()
        if HEADLESS:
            return
        try:
            cdp = self.ctx.new_cdp_session(pg)
            wid = cdp.send("Browser.getWindowForTarget")["windowId"]
            cdp.send("Browser.setWindowBounds", {"windowId": wid, "bounds": {"windowState": "minimized"}})
            cdp.send("Browser.setWindowBounds", {"windowId": wid, "bounds": {"windowState": "maximized"}})
            cdp.detach()
        except Exception:
            pass

    # Chrome cho muasamcong được mở như Chrome BÌNH THƯỜNG (không qua chế độ tự động hóa của Playwright, vốn làm
    # reCAPTCHA đăng nhập hỏi mãi không qua). Chrome chạy với hồ sơ riêng của Tool Bid và cổng gỡ lỗi chỉ nghe
    # trên 127.0.0.1; Tool Bid gắn vào sau qua CDP. Người dùng tự đăng nhập, tự giải captcha như trên Chrome thường.
    def _cong_cdp(self):
        f = DATA / "cdp_port.txt"
        try:
            cong = int(f.read_text().strip())
        except Exception:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                cong = s.getsockname()[1]
            f.write_text(str(cong))
        return cong

    @staticmethod
    def _cdp_san_sang(cong):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{cong}/json/version", timeout=1) as r:
                return "webSocketDebuggerUrl" in json.loads(r.read().decode("utf-8"))
        except Exception:
            return False

    def _mo_chrome_thuong(self):
        """Gắn vào Chrome của Tool Bid nếu đang mở, nếu không thì mở mới. Trả về True nếu là Chrome vừa mở."""
        cong = self._cong_cdp()
        moi = False
        if not self._cdp_san_sang(cong):
            chrome = tim_chrome()
            if not chrome:
                raise RuntimeError("không tìm thấy chrome.exe")
            subprocess.Popen([chrome, f"--user-data-dir={self._profile()}", f"--remote-debugging-port={cong}",
                              "--remote-debugging-address=127.0.0.1", "--no-first-run", "--no-default-browser-check",
                              "--start-maximized", *CHROME_ARGS, "about:blank"])
            moi = True
            for _ in range(60):
                if self._cdp_san_sang(cong):
                    break
                time.sleep(0.25)
            else:
                raise RuntimeError("Chrome không mở cổng điều khiển (có thể hồ sơ Tool Bid đang bị một Chrome khác giữ)")
        self.browser = self.pw.chromium.connect_over_cdp(f"http://127.0.0.1:{cong}")
        self.browser.on("disconnected", lambda *_: setattr(self, "ctx", None))
        self.ctx = self.browser.contexts[0] if self.browser.contexts else self.browser.new_context()
        return moi

    def _mo(self):
        from playwright.sync_api import sync_playwright
        if self.ctx:
            try:
                self._dua_len_truoc()          # đã mở: dùng lại cửa sổ cũ, không mở cửa sổ mới
                return
            except Exception:
                self._dong(dong_chrome=False)
        cap_nhat(browser="dang_mo", error="")
        if not self.pw:
            self.pw = sync_playwright().start()
        self.browser = None
        try:
            if HEADLESS:                       # chỉ dùng cho kiểm thử tự động
                self.ctx = self.pw.chromium.launch_persistent_context(
                    self._profile(), channel="chrome", headless=True, args=CHROME_ARGS)
                self.ctx.on("close", lambda *_: setattr(self, "ctx", None))
                moi = True
            else:
                moi = self._mo_chrome_thuong()
        except Exception as e:
            self.ctx = None
            cap_nhat(browser="dong", error="Không mở được Google Chrome: " + str(e).splitlines()[0])
            return
        if moi:
            self._nap_phien()
            pages = [p for p in self.ctx.pages if not p.url.startswith(("chrome://", "chrome-extension://", "devtools://"))]
            page = pages[0] if pages else self.ctx.new_page()
            try:
                page.goto(URL_MSC, timeout=30000)
            except Exception as e:
                ghi_log("Không mở được trang", str(e).splitlines()[0], True)
        cap_nhat(browser="mo")
        self._dua_len_truoc()

    def _dong(self, dong_chrome=True):
        try:
            if self.ctx:
                self._luu_phien()
                if getattr(self, "browser", None):
                    if dong_chrome:
                        try:
                            self.browser.new_browser_cdp_session().send("Browser.close")
                        except Exception:
                            pass
                    self.browser.close()       # với Chrome gắn qua CDP: chỉ ngắt kết nối
                else:
                    self.ctx.close()
        except Exception:
            pass
        self.ctx = None
        self.browser = None
        cap_nhat(browser="dong", detected=None, hsdt=None)

    def _tim_tab_chao_gia(self):
        """Tìm trong các tab của cửa sổ Tool Bid tab đang ở màn hình Chào giá."""
        if not self.ctx:
            return None, None
        for pg in reversed(self.ctx.pages):
            try:
                mh = ManHinhMuaSamCong(pg, {})
                snap = mh.chup()
                return mh, snap
            except Exception:
                continue
        return None, None

    def _doc_hsdt(self):
        """Màn hình Lập e-HSDT (gói nộp hồ sơ, không có phiên chào giá): chỉ đọc, không điền, không bấm."""
        for pg in reversed(self.ctx.pages if self.ctx else []):
            try:
                o = hsdt.doc(pg)
                if o:
                    return o
            except Exception:
                continue
        return None

    def _dong_y_giam_gia(self):
        """Hộp thoại "đồng ý giảm giá" của muasamcong: bấm Đồng ý nếu người dùng bật chế độ này."""
        if not SETTINGS.get("tu_dong_y_giam_gia"):
            return
        for pg in list(self.ctx.pages if self.ctx else []):
            try:
                da = xac_nhan_giam.thu_bam(pg)
            except Exception:
                continue
            if da:
                ghi_log("Đồng ý giảm giá", "Tool Bid đã bấm Đồng ý: " + da)

    def _thong_tin_goi(self, mh, snap):
        try:
            text = mh.page.locator("body").inner_text(timeout=2000)
        except Exception:
            text = ""
        m = re.search(r"(IB\d{6,14})\s*-\s*([^\n|]+)", text)
        lo = len(re.findall(r"phần lô", text, re.I)) >= 2
        return {"ma": m.group(1) if m else "", "tieu_de": m.group(2).strip() if m else "",
                "gia_tran": snap.gia_tran, "buoc_gia": snap.buoc_gia, "con_lai": snap.con_lai_giay,
                "gia_thap_nhat": snap.gia_thap_nhat, "gia_cua_toi": snap.gia_cua_toi,
                "hang": snap.thu_hang, "nhieu_lo": lo, "luc": time.time()}

    # --- tự mở / tìm gói (mo_goi.py) ---
    def _lam_viec(self, loai, arg):
        if self.rules:                         # đọc giá và chốt giờ cần trọn luồng trình duyệt; không chen việc khác vào
            cap_nhat(error="Bot đang chạy: không tự mở hay tìm gói khác lúc này.")
            return
        self._huy_viec()
        ma = arg if loai == "mo" else ""

        def bao(trang_thai, chu):
            cap_nhat(viec={"loai": loai, "ma": ma, "trang_thai": trang_thai, "chu": chu})
        bao("dang", "Đang mở cửa sổ muasamcong…")
        if loai == "tim":
            cap_nhat(tim=None)
        if not self.ctx:
            self._mo()
        if not self.ctx:
            bao("loi", STATE["error"] or "Không mở được cửa sổ muasamcong.")
            return
        cap_nhat(error="")
        m = mo_goi.MoGoi(self.ctx, URL_MSC, bao, self._ghi_mo_goi, self._dua_len_truoc, self.dia_chi)
        self.viec = m.mo(ma) if loai == "mo" else m.tim(arg, lambda ds, n: cap_nhat(tim={"ds": ds, "da_doc": n}))
        self.viec_bao = bao

    @staticmethod
    def _ghi_mo_goi(dong):
        try:
            with (DATA / "nhat_ky" / "mo_goi.txt").open("a", encoding="utf-8") as f:
                f.write(f"{datetime.now().isoformat(timespec='seconds')} [bản {VERSION}] {dong}\n")
        except Exception:
            pass

    def _huy_viec(self, chu=""):
        if self.viec:
            self.viec.close()
            self.viec = None
            if chu:
                self.viec_bao("loi", chu)

    def _buoc_viec(self):
        """Chạy một bước của việc đang làm. Trả về thời gian nghỉ."""
        try:
            return next(self.viec)
        except StopIteration:
            self._luu_dia_chi()
        except mo_goi.LoiMoGoi as e:
            self.viec_bao("loi", str(e))
        except Exception as e:
            self._ghi_mo_goi("lỗi: " + str(e).splitlines()[0][:300])
            self.viec_bao("loi", "Không làm tiếp được: " + (str(e).splitlines() or [""])[0][:160])
        self.viec = None
        return 0.3

    def _luu_dia_chi(self):
        while len(self.dia_chi) > 300:
            self.dia_chi.pop(next(iter(self.dia_chi)))
        ghi_json("goi_da_mo.json", self.dia_chi)

    def _nho_goi(self, ma, url):
        """Gói đang ở tab Chào giá: nhớ địa chỉ phiên để lần sau mở thẳng, không cần tìm lại."""
        if not ma or "/bidonlinefe/" not in url or (self.dia_chi.get(ma) or {}).get("phien") == url:
            return
        self.dia_chi[ma] = dict(self.dia_chi.pop(ma, {}), phien=url)
        self._luu_dia_chi()

    # --- bot ---
    def _bat_dau(self, rules):
        bq = ban_quyen()
        if not bq["valid"]:
            cap_nhat(error="Không bật được bot: " + bq["message"])
            return
        mh, snap = self._tim_tab_chao_gia()
        if not mh:
            cap_nhat(error="Chưa thấy tab Chào giá trong cửa sổ muasamcong của Tool Bid.")
            return
        if DEMO and not mh.page.url.startswith("file:"):
            cap_nhat(error="Chế độ chạy thử chỉ dùng với trang giả lập. Mở Tool Bid bình thường để chạy trên muasamcong.")
            return
        info = self._thong_tin_goi(mh, snap)
        if info["nhieu_lo"]:
            cap_nhat(error="Gói chia nhiều lô: bản này chưa hỗ trợ. Hãy chào giá tay.")
            return
        pt = STATE.get("phan_tich")
        gia_san = int(rules.get("gia_san") or 0)
        if pt:
            if pt.get("ma") and info["ma"] and pt["ma"].strip().upper() != info["ma"].strip().upper():
                cap_nhat(error=f"File phân tích giá là của gói {pt['ma']}, nhưng tab Chào giá đang mở gói {info['ma']}.")
                return
            if pt["gia_san_co_lai"] > snap.gia_tran:
                v = lambda n: f"{n:,}".replace(",", ".")
                cap_nhat(error=f"Giá thấp nhất còn lãi ({v(pt['gia_san_co_lai'])} đ) cao hơn giá trần ({v(snap.gia_tran)} đ): "
                               "gói này không có lãi, bot không chạy.")
                return
            if gia_san < pt["gia_san_co_lai"]:
                gia_san = pt["gia_san_co_lai"]
                rules = dict(rules, gia_san=gia_san)
        elif SETTINGS.get("bat_buoc_phan_tich") and not DEMO:
            cap_nhat(error="Cần tải file Excel phân tích giá trước khi bật bot (Cài đặt › có thể tắt yêu cầu này).")
            return
        if gia_san <= 0:
            cap_nhat(error="Chưa có giá sàn.")
            return
        r = Rules(gia_san=gia_san, so_buoc_giam=int(rules.get("so_buoc_giam", 1)),
                  bat_dau_truoc_ket_thuc_giay=int(rules.get("bat_dau_truoc_ket_thuc_giay", 0)),
                  chot_cuoi_giay=int(rules.get("chot_cuoi_giay", 5)),
                  so_lan_bid_toi_da=int(rules.get("so_lan_bid_toi_da", 100)),
                  khoang_nghi_giay=float(rules.get("khoang_nghi_giay", 1.5)),
                  che_do=rules.get("che_do", "tu_dong"))
        if r.gia_san > snap.gia_tran:
            cap_nhat(error="Giá sàn cao hơn giá trần.")
            return
        # ---- chế độ Chốt giây cuối ----
        self.chot = None
        if rules.get("kieu") == "chot":
            base = max(int(rules.get("gia_chot") or 0), r.gia_san)
            gia_chot = base   # chốt đúng giá sàn bạn nhập (muasamcong nhận giá lẻ, không cần khớp lưới tính từ giá trần)
            truoc = rules.get("truoc_gio_dong_giay")
            truoc = float(truoc) if truoc not in (None, "") else 0.5
            gio_dong = None
            if rules.get("gio_dong"):
                gio_dong = gio_sang_epoch(str(rules["gio_dong"]))
                if gio_dong is None:
                    cap_nhat(error="Giờ đóng phiên không đúng dạng (ví dụ 10:00:00).")
                    return
                # Ô chỉ có giờ, không có ngày: chọn ngày khớp nhất với đồng hồ "Thời gian còn lại" trên trang
                # (vd hôm nay 10:54 nhập 14:00:00 mà trang còn 1 ngày 3 giờ → 14:00 ngày mai).
                uoc = time.time() + snap.con_lai_giay
                gio_dong = min((gio_dong + k * 86400 for k in range(-1, 15)), key=lambda e: abs(e - uoc))
                if abs(gio_dong - uoc) > 120:
                    cap_nhat(error=f"Giờ đóng bạn nhập lệch {abs(gio_dong - uoc) / 60:.0f} phút so với đồng hồ trên trang. "
                                   "Kiểm tra lại hoặc để trống ô Giờ đóng phiên.")
                    return
            dh = None
            if mh.page.url.startswith(("http://", "https://")):
                dh = DongHoMayChu(mh.page.url).chay_nen()
            self.chot = {"gia": gia_chot, "truoc": min(5.0, max(0.15, truoc)),
                         "giu_hang": bool(rules.get("giu_hang_truoc_chot")), "da_dien": False, "da_chot": False,
                         "tick_lo": None, "tick_hi": None, "prev": None, "t_prev": None, "tre": None,
                         "gio_dong_nhap": gio_dong, "gio_dong_trang": mh.doc_gio_dong() if hasattr(mh, "doc_gio_dong") else None,
                         "dong_ho": dh, "da_dong_bo_lai": False, "nguon_bao": None}
            r.bat_dau_truoc_ket_thuc_giay, r.chot_cuoi_giay = 0, 0
        self.rules, self.st, self.page_mh = r, State(), mh
        mh.ma_goi = info["ma"]          # trước mỗi lần bấm, kiểm tra tab vẫn là gói này
        self.bao_san, self.lan_vuot_truoc, self.de_xuat_cuoi, self.last_snap = False, None, None, snap
        ten = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + (info["ma"] or "phien")
        self.csv = (DATA / "nhat_ky" / f"{ten}.csv").open("w", encoding="utf-8-sig")
        self.csv.write("thoi_gian,con_lai_s,gia_thap_nhat,gia_cua_toi,hang,hanh_dong,gia,ly_do\n")
        giu_may_thuc(True)
        cap_nhat(running=True, mode=r.che_do, rules=rules, result=None, error="", log=[], n_bid=0,
                 n_vuot=0, dot="xanh", act="Bắt đầu theo dõi", why="", detected=info,
                 phien={"ma": info["ma"], "tieu_de": info["tieu_de"], "gia_tran": snap.gia_tran,
                        "buoc_gia": snap.buoc_gia, "bat_dau": datetime.now().isoformat(timespec="seconds"),
                        "nhat_ky": str(self.csv.name),
                        "phan_tich": ({k: pt[k] for k in ("ma", "vat", "lai_toi_thieu", "gia_von", "chi_phi_tien",
                                                          "chi_phi_pt", "gia_san_co_lai", "gia_hoa_von")} if pt else None)})
        if pt:
            ghi_log("Phân tích giá", f"giá thấp nhất còn lãi {pt['gia_san_co_lai']:,} đ (lãi tối thiểu "
                    f"{pt['lai_toi_thieu'] * 100:g}%)".replace(",", "."))
        ghi_log("Bắt đầu", "giá sàn " + f"{r.gia_san:,}".replace(",", ".") + f" đ, chế độ {'tự động' if r.che_do == 'tu_dong' else 'đề xuất'}")
        if self.chot:
            ghi_log("Chốt giây cuối", "im lặng tới cuối phiên rồi chốt " + f"{self.chot['gia']:,}".replace(",", ".")
                    + f" đ để hệ thống nhận khoảng {self.chot['truoc']:.2f} giây trước giờ đóng")
        canh_bao(f"Bắt đầu phiên {info['ma']}. Giá sàn {r.gia_san:,} đ".replace(",", "."))

    def _ket_thuc(self, snap, ly_do):
        r = self.rules
        hang = snap.thu_hang if snap else None
        gia = snap.gia_cua_toi if snap else None
        with LOCK:
            phien = dict(STATE.get("phien") or {})
            n_bid, n_vuot = STATE["n_bid"], STATE["n_vuot"]
        kq = dict(phien, ket_thuc=datetime.now().isoformat(timespec="seconds"), hang=hang, gia_cuoi=gia,
                  gia_san=r.gia_san, n_bid=n_bid, n_vuot=n_vuot, ly_do=ly_do,
                  lai_du_kien=PTG.lai_tai_gia(phien.get("phan_tich"), gia))
        HISTORY.insert(0, kq)
        ghi_json("lich_su.json", HISTORY[:500])
        if self.csv:
            self.csv.close()
            self.csv = None
        giu_may_thuc(False)
        if getattr(self, "chot", None) and self.chot.get("dong_ho"):
            self.chot["dong_ho"].dung()
        self.rules = None
        msg = (f"Kết thúc phiên {phien.get('ma','')}: hạng {hang or '–'}, giá " + f"{gia:,}".replace(",", ".") + " đ"
               if gia else f"Kết thúc phiên {phien.get('ma','')}: chưa có giá chào")
        ghi_log("Kết thúc", msg, hang != 1)
        canh_bao(msg)
        cap_nhat(running=False, result=kq, act=("Giữ hạng 1 đến hết phiên" if hang == 1 else msg),
                 dot="xam", why=ly_do)

    def _mot_nhip(self):
        r, st = self.rules, self.st
        t_doc0 = time.monotonic()
        try:
            snap = self.page_mh.chup()
            self.t_doc = (t_doc0, time.monotonic())
        except Exception as e:
            mh, snap = self._tim_tab_chao_gia()
            last = getattr(self, "last_snap", None)
            if not mh and last and last.con_lai_giay <= 3:
                self._ket_thuc(last, "Hết thời gian chào giá")
                return 1.0
            if not mh:
                st.loi = getattr(st, "loi", 0) + 1
                cap_nhat(dot="do", act="Không đọc được màn hình Chào giá", why=str(e).splitlines()[0][:160])
                if st.loi == 5:
                    canh_bao("MẤT MÀN HÌNH CHÀO GIÁ – vào xử lý tay ngay!")
                    ghi_log("Cảnh báo", "không đọc được màn hình 5 lần liên tiếp", True)
                return 1.0
            mh.ma_goi = getattr(self.page_mh, "ma_goi", "")
            self.page_mh = mh
            self.t_doc = (t_doc0, time.monotonic())
        st.loi = 0
        self.last_snap = snap
        with LOCK:
            ph = (STATE.get("phien") or {}).get("phan_tich")
            STATE["lai"] = PTG.lai_tai_gia(ph, snap.gia_cua_toi) if ph else None
        if self.lan_vuot_truoc is not None and snap.thu_hang and snap.thu_hang > 1 and self.lan_vuot_truoc == 1:
            with LOCK:
                STATE["n_vuot"] += 1
            ghi_log("Bị vượt", f"giá thấp nhất mới {snap.gia_thap_nhat:,} đ".replace(",", "."), True)
        self.lan_vuot_truoc = snap.thu_hang
        r.che_do = STATE["mode"]
        d = quyet_dinh(snap, r, st, time.monotonic())
        if self.csv:
            self.csv.write(f"{datetime.now().isoformat(timespec='milliseconds')},{snap.con_lai_giay:.1f},"
                           f"{snap.gia_thap_nhat or ''},{snap.gia_cua_toi or ''},{snap.thu_hang or ''},"
                           f"{d.hanh_dong},{d.gia or ''},\"{d.ly_do}\"\n")
        info = self._thong_tin_goi(self.page_mh, snap) if int(time.time()) % 5 == 0 else None
        with LOCK:
            if info:
                STATE["detected"] = info
            elif STATE["detected"]:
                STATE["detected"].update(con_lai=snap.con_lai_giay, gia_thap_nhat=snap.gia_thap_nhat,
                                         gia_cua_toi=snap.gia_cua_toi, hang=snap.thu_hang, luc=time.time())
        if d.hanh_dong == "dung" and snap.con_lai_giay <= 0:
            self._ket_thuc(snap, "Hết thời gian chào giá")
            return 1.0
        if self.chot:
            nghi = self._nhip_chot(snap, d)
            if nghi is not None:
                return nghi
        if d.hanh_dong == "cho" and st.da_cham_san:
            cap_nhat(dot="do", act="Đã chạm giá sàn, chỉ theo dõi", why="Không vượt được mà không xuống dưới giá sàn")
        elif d.hanh_dong == "cho":
            cap_nhat(dot="xanh", act="Đang giữ hạng 1" if snap.thu_hang == 1 else "Đang chờ", why=d.ly_do)
        elif d.hanh_dong == "dung":
            if not self.bao_san:
                self.bao_san = True
                ghi_log("Chạm giá sàn", d.ly_do, True)
                canh_bao("Chạm giá sàn: " + d.ly_do)
            cap_nhat(dot="do", act="Dừng giảm: đã chạm giá sàn", why=d.ly_do)
        elif d.hanh_dong == "de_xuat":
            if self.de_xuat_cuoi != d.gia:
                self.de_xuat_cuoi = d.gia
                ghi_log("Đề xuất", f"nên chào {d.gia:,} đ – {d.ly_do}".replace(",", "."), True)
                canh_bao(f"Đề xuất chào {d.gia:,} đ".replace(",", "."))
            cap_nhat(dot="cam", act=f"Đề xuất chào {d.gia:,} đ".replace(",", "."), why=d.ly_do)
        elif d.hanh_dong == "bid":
            cap_nhat(act=f"Đang chào {d.gia:,} đ…".replace(",", "."), why=d.ly_do)
            try:
                tre = self.page_mh.chao_gia(d.gia)
                if self.chot:
                    self.chot["da_dien"] = False
                st.so_lan_da_bid += 1
                st.lan_bid_cuoi = time.monotonic()
                with LOCK:
                    STATE["n_bid"] += 1
                ghi_log(f"Chào {d.gia:,} đ".replace(",", "."), "thành công · " + d.ly_do)
                canh_bao(f"Đã chào {d.gia:,} đ (lần {st.so_lan_da_bid})".replace(",", "."))
            except HopThoaiLa as e:
                st.lan_bid_cuoi = time.monotonic()
                if getattr(self, "_hop_la", None) != str(e):      # ghi 1 lần cho mỗi hộp, không bấm lặp
                    self._hop_la = str(e)
                    ghi_log("Hộp thoại lạ – chưa bấm", f"[bản {VERSION}] {e}", True)
                    canh_bao("muasamcong đang hiện hộp thoại Tool Bid không nhận ra – vào xem ngay")
                return 1.0
            except Exception as e:
                ghi_log("Lỗi chào giá", f"[bản {VERSION}] " + str(e).splitlines()[0][:200], True)
                canh_bao(f"LỖI CHÀO GIÁ {d.gia:,} đ – kiểm tra ngay".replace(",", "."))
        gan_het = r.chot_cuoi_giay and snap.con_lai_giay <= r.chot_cuoi_giay + 10
        return 0.25 if gan_het else 0.4       # đọc màn hình dày hơn để phát hiện mất hạng nhanh (chỉ đọc chữ, nhẹ)

    # ---------------- Chốt giây cuối ----------------
    def _cap_nhat_tick(self, snap):
        """Mỗi lần đọc đồng hồ trang (hiện số giây nguyên, làm tròn LÊN) cho một khoảng chứa giờ đóng:
        còn N giây trong lúc đọc [t0, t1]  →  giờ đóng ∈ (t0 + N − 1, t1 + N]  (theo time.monotonic).
        Giao các khoảng lại; lúc đồng hồ trang nhảy số khoảng này hẹp còn cỡ thời gian 1 lần đọc (~50 ms)."""
        c = self.chot
        t0, t1 = getattr(self, "t_doc", (time.monotonic(), time.monotonic()))
        n = snap.con_lai_giay
        if n is None or n <= 0:
            return
        lo, hi = t0 + n - 1, t1 + n
        if c["tick_lo"] is None or max(lo, c["tick_lo"]) > min(hi, c["tick_hi"]):
            c["tick_lo"], c["tick_hi"] = lo, hi       # lần đầu, hoặc đồng hồ trang nhảy bất thường → làm lại
        else:
            c["tick_lo"], c["tick_hi"] = max(lo, c["tick_lo"]), min(hi, c["tick_hi"])

    def _gio_dong(self):
        """Giờ đóng phiên theo time.monotonic(): (giờ_đóng, sai_số_giây, nguồn) hoặc None.
        Ưu tiên: giờ đóng nhập tay / đọc trên trang + giờ máy chủ  >  đồng hồ trang làm tròn theo giờ máy chủ  >  đồng hồ trang."""
        c = self.chot
        dh = c["dong_ho"]
        lech = dh.lech() if dh and dh.da_dong_bo() else None
        ss = dh.sai_so() if lech is not None else None
        lo, hi = c["tick_lo"], c["tick_hi"]
        hop_le = lambda e: lo is None or (lo - 1.5 <= e <= hi + 1.2)
        may = time.time() - time.monotonic()
        for ten, ep in (("giờ đóng bạn nhập", c["gio_dong_nhap"]), ("giờ đóng ghi trên trang", c["gio_dong_trang"])):
            if ep:
                e, sai = (ep - lech, ss) if lech is not None else (ep - may, 0.3)
                if hop_le(e):
                    return e, sai, ten + (" + giờ máy chủ" if lech is not None else " (theo giờ máy, chưa có giờ máy chủ)")
                if not c.get("bao_lech_" + ten):
                    c["bao_lech_" + ten] = True
                    ghi_log("Bỏ qua " + ten, "lệch quá xa đồng hồ trên trang, dùng đồng hồ trang", True)
        if lo is None:
            return None
        if lech is not None and hi - lo < 0.5:
            s_lo, s_hi = lo + lech, hi + lech
            phut = round(s_lo / 60) * 60
            if -1.5 <= phut - s_lo <= 1.2:                    # phiên thường đóng tròn phút (vd 10:00:00)
                return phut - lech, ss, "đồng hồ trang, làm tròn phút theo giờ máy chủ"
            giay = math.ceil(s_lo - 0.15)
            if giay <= s_hi + 0.15:                           # đồng hồ trang khớp giây máy chủ
                return min(giay, s_hi) - lech, ss, "đồng hồ trang, khớp giây máy chủ"
        return lo, 0.0, "đồng hồ trang (giờ máy)"

    def _nhip_chot(self, snap, d):
        """Chốt giây cuối. Trả về thời gian nghỉ, hoặc None để cho phép luồng giữ hạng 1 bình thường chạy tiếp."""
        c, now = self.chot, time.monotonic()
        v = lambda n: f"{n:,}".replace(",", ".")
        self._cap_nhat_tick(snap)
        dh = c["dong_ho"]
        g = self._gio_dong()
        if g:
            end, sai, nguon = g
        else:
            end, sai, nguon = now + snap.con_lai_giay - 1, 0.0, "đồng hồ trang (ước lượng thô)"
        left = end - now
        mot_chieu = dh.mot_chieu() if dh and dh.rtt_min else 0.05
        fire = end - c["truoc"] - mot_chieu - min(sai, 1.0)
        if nguon != c["nguon_bao"] and left < 600 and (not dh or dh.lech() is not None or left < 30):
            c["nguon_bao"] = nguon
            ghi_log("Giờ đóng phiên", f"theo {nguon}" + (f"; {dh.mo_ta()}" if dh else ""))
        if dh and left <= 75 and not c["da_dong_bo_lai"]:
            c["da_dong_bo_lai"] = True
            dh.dong_bo_lai()                       # đo lại giờ máy chủ ngay trước giờ chốt
        if dh and left <= 8:
            dh.dung()                              # thôi hỏi giờ, nhường mạng cho lệnh chào giá
        if snap.gia_cua_toi is not None and snap.gia_cua_toi - snap.buoc_gia < c["gia"]:
            # giá mới phải thấp hơn giá của mình ít nhất 1 bước: đã ở (gần) giá chốt, không hạ thêm được
            cap_nhat(dot="xanh", act=f"Đã ở giá chốt {v(snap.gia_cua_toi)} đ", why="Chờ hết phiên")
            return 0.2 if left < 30 else 1.0
        if c["giu_hang"] and left > 15 and not c["da_chot"]:
            return None
        if self.rules.che_do != "tu_dong":
            if left <= 20 and not c["da_chot"]:
                c["da_chot"] = True
                ghi_log("Đề xuất chốt", f"bấm chào {v(c['gia'])} đ khi còn khoảng {end - fire + 0.3:.1f} giây", True)
                canh_bao(f"CHỐT GIÂY CUỐI: hãy chào {v(c['gia'])} đ ngay trước khi hết giờ")
            cap_nhat(dot="cam", act=f"Đề xuất chốt {v(c['gia'])} đ ở giây cuối",
                     why=f"Chế độ đề xuất: người bấm · còn {max(0, left):.1f} giây")
            return 0.1 if left < 12 else 0.5
        if not c["da_dien"] and left <= 10:
            try:
                self.page_mh.dien_gia(c["gia"])
                c["da_dien"] = True
                ghi_log("Điền sẵn", f"{v(c['gia'])} đ, đã nhấn Enter kiểm tra đơn giá; sẽ bấm khi còn {end - fire:.2f} giây")
            except Exception as e:
                ghi_log("Lỗi điền sẵn", f"[bản {VERSION}] " + str(e).splitlines()[0][:160], True)
        if c["da_dien"] and not c.get("da_kiem_tra") and left <= 4:
            c["da_kiem_tra"] = True                  # trang có thể đã vẽ lại ô nhập khi đối thủ chào → điền lại
            try:
                cb = self.page_mh.chuan_bi_bam(True)
                if cb.get("gia_o") != str(c["gia"]):
                    self.page_mh.dien_gia(c["gia"])
                    ghi_log("Điền lại", f"ô giá đang là '{cb.get('gia_o')}', đã điền lại {v(c['gia'])} đ")
            except Exception as e:
                ghi_log("Lỗi kiểm tra ô giá", f"[bản {VERSION}] " + str(e).splitlines()[0][:160], True)
        if c["da_dien"] and not c["da_chot"] and fire - time.monotonic() <= 1.0:
            c["da_chot"] = True
            self._ban_chot(end, fire, mot_chieu, nguon)
            return 0.05
        if not c["da_chot"]:
            cap_nhat(dot="xanh", act=f"Im lặng chờ chốt {v(c['gia'])} đ",
                     why=f"Sẽ bấm khi còn {end - fire:.2f} giây để hệ thống nhận trước giờ đóng ~{c['truoc']:.2f} giây"
                         + (f" · còn {left:.0f} giây" if left < 120 else "")
                         + (f" · {dh.mo_ta()}" if dh else ""))
        return 0.05 if left < 12 else (0.2 if left < 60 else 1.0)

    def _ban_chot(self, end, fire, mot_chieu, nguon):
        """Chờ chính xác tới giờ bắn, bấm bằng 1 cú click đã đo sẵn toạ độ; không thấy xác nhận kịp thì bắn dự phòng."""
        c, mh = self.chot, self.page_mh
        v = lambda n: f"{n:,}".replace(",", ".")
        gia = str(c["gia"])
        try:
            cb = mh.chuan_bi_bam(True)
            if cb.get("gia_o") != gia:
                mh.dien_gia(c["gia"])
                cb = mh.chuan_bi_bam(False)
        except Exception as e:
            cb = None
            ghi_log("Lỗi chuẩn bị bấm", f"[bản {VERSION}] " + str(e).splitlines()[0][:160], True)
        # muasamcong hỏi "Bạn có xác nhận chào giá ...?" (Không / Có): mở sẵn hộp này trước giờ bắn,
        # tới giờ chỉ bấm "Có" – chính cú bấm "Có" mới gửi giá lên máy chủ, nên giờ bắn tính theo cú bấm này.
        san = None
        if cb and fire - time.monotonic() > 0.35:
            try:
                san = mh.mo_hop_xac_nhan(c["gia"], cb, cho=max(0.2, min(0.6, fire - time.monotonic() - 0.1)))
            except HopThoaiLa as e:
                ghi_log("Hộp xác nhận lúc chốt – không bấm Có", f"[bản {VERSION}] {e}", True)
                san = None
            except Exception as e:
                ghi_log("Lỗi mở hộp xác nhận", f"[bản {VERSION}] " + str(e).splitlines()[0][:160], True)
            if san and san[0] == "da_chao":
                ghi_log("Chốt sớm", "trang không hỏi xác nhận nên giá đã gửi ngay khi mở hộp (sớm hơn dự kiến dưới 1 giây)", True)
            elif san and san[0] == "san":
                ghi_log("Hộp xác nhận đã mở sẵn", san[2][:160])
        # chờ chính xác: ngủ tới sát giờ rồi quay vòng vài ms cuối
        while True:
            r = fire - time.monotonic()
            if r <= 0:
                break
            if r > 0.03:
                time.sleep(r - 0.02)
        lan, ket_qua, t_bam = 0, None, []
        han_du_phong = end - mot_chieu - 0.06      # sau mốc này bắn lại cũng không kịp
        han_cho = 0.0
        while True:
            now = time.monotonic()
            if lan == 0 or (now >= han_cho and lan < 3 and now < han_du_phong):
                try:
                    if lan > 0:
                        cb = mh.chuan_bi_bam(True)
                        if cb.get("da_xong"):
                            ket_qua = "ok"
                            break
                        if cb.get("gia_o") != gia and time.monotonic() + 0.25 < han_du_phong:
                            mh.dien_gia(c["gia"])
                            cb = mh.chuan_bi_bam(False)
                    t = time.monotonic()
                    if lan == 0 and san and san[0] == "san":
                        mh.bam_toa_do(san[1])          # bấm "Có" trên hộp đã mở sẵn
                    elif lan == 0 and san and san[0] == "da_chao":
                        pass
                    else:
                        mh.bam_nhanh(cb)
                    t_bam.append(t)
                except Exception as e:
                    ghi_log("Lỗi bấm chốt", f"[bản {VERSION}] " + str(e).splitlines()[0][:160], True)
                    t_bam.append(time.monotonic())
                lan += 1
                han_cho = time.monotonic() + max(0.3, 2 * mot_chieu + 0.2)
            try:
                if mh.da_chao_thanh_cong():
                    ket_qua = "ok"
                    break
                hop = mh.xac_nhan_neu_co(c["gia"])   # hộp "Bạn có chắc chắn chào giá X?": đúng giá thì bấm đồng ý ngay
                if hop:
                    if hop[0] == "ok":
                        ket_qua = "ok"
                        break
                    if hop[0] == "da_xac_nhan":
                        ghi_log("Xác nhận chào giá", "Tool Bid đã bấm đồng ý: " + hop[1])
                        han_cho = time.monotonic() + max(0.3, 2 * mot_chieu + 0.2)   # chờ hệ thống trả lời, chưa bấm lại
                    elif not c.get("hop_" + hop[0] + hop[1]):
                        c["hop_" + hop[0] + hop[1]] = True
                        ghi_log("Hộp thoại lúc chốt" + (" – chưa bấm" if hop[0] == "la" else ""), f"[bản {VERSION}] {hop[1]}", True)
                        if hop[0] == "la":
                            lan = 99                  # không bấm Chào giá thêm khi có hộp lạ
            except Exception:
                pass
            if now > end + 3:
                break
            time.sleep(0.01)
        t_xong = time.monotonic()
        with LOCK:
            STATE["n_bid"] += len(t_bam)
        self.st.so_lan_da_bid += len(t_bam)
        chi_tiet = "; ".join(f"lần {i + 1} bấm lúc còn {end - t:.2f} giây" for i, t in enumerate(t_bam))
        if ket_qua == "ok":
            ghi_log(f"Chốt {v(c['gia'])} đ", f"{chi_tiet}; hệ thống xác nhận sau {t_xong - t_bam[0]:.2f} giây "
                    f"(ước tính hệ thống nhận lúc còn ~{end - t_bam[-1] - mot_chieu:.2f} giây; giờ đóng theo {nguon})")
            canh_bao(f"Đã chốt {v(c['gia'])} đ ở giây cuối")
            mh.dong_thong_bao()
        else:
            ghi_log("Chốt chưa được xác nhận", f"{chi_tiet}; không thấy thông báo thành công – xem lại Lịch sử chào giá", True)
            canh_bao("CHỐT GIÂY CUỐI CHƯA ĐƯỢC XÁC NHẬN – kiểm tra ngay")

    def run(self):
        nghi = 1.0
        while True:
            try:
                cmd, arg = self.q.get(timeout=nghi)
                if cmd == "mo":
                    self._mo()
                elif cmd == "dong":
                    self._huy_viec("Đã dừng vì cửa sổ muasamcong đóng.")
                    self._dong()
                elif cmd == "bat_dau" and not self.rules:
                    self._huy_viec("Đã dừng để bật bot.")
                    self._bat_dau(arg)
                elif cmd in ("mo_goi", "tim_goi"):
                    self._lam_viec(cmd[:-4], arg)
                elif cmd == "huy_viec":
                    self._huy_viec("Đã dừng.")
                elif cmd == "dung" and self.rules:
                    self._ket_thuc(None, "Người dùng bấm dừng khẩn cấp")
                    cap_nhat(dot="do", act="Bot đã dừng. Bạn tự chào giá nếu cần.")
                continue
            except queue.Empty:
                pass
            except Exception as e:
                cap_nhat(error=str(e).splitlines()[0][:200])
            try:
                if self.ctx is None:
                    self._huy_viec("Cửa sổ muasamcong đã đóng.")
                if self.ctx is None and STATE["browser"] == "mo":
                    cap_nhat(browser="dong", detected=None)
                if self.rules:
                    nghi = self._mot_nhip()
                else:
                    nghi = 1.0
                    if self.ctx:
                        self._dong_y_giam_gia()
                        mh, snap = self._tim_tab_chao_gia()
                        info = self._thong_tin_goi(mh, snap) if mh else None
                        cap_nhat(detected=info)
                        if mh:
                            self._nho_goi(info["ma"], mh.page.url)
                            cap_nhat(hsdt=None)
                        elif time.monotonic() - getattr(self, "_luc_doc_hsdt", 0) > 3:
                            self._luc_doc_hsdt = time.monotonic()
                            cap_nhat(hsdt=self._doc_hsdt())
                        if time.monotonic() - getattr(self, "_luc_luu_phien", 0) > 5:
                            self._luu_phien()
                        if self.viec:
                            nghi = self._buoc_viec()
            except Exception as e:
                cap_nhat(error=str(e).splitlines()[0][:200])
                nghi = 1.0


WORKER = BrowserWorker()


# ---------------- kiểm tra máy ----------------
def tim_chrome():
    cands = [shutil.which("chrome"), shutil.which("google-chrome"), shutil.which("chromium")]
    if os.name == "nt":
        for base in [os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"), os.environ.get("LOCALAPPDATA")]:
            if base:
                cands.append(str(Path(base) / "Google/Chrome/Application/chrome.exe"))
    else:
        cands += ["/usr/bin/google-chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    return next((c for c in cands if c and Path(c).exists()), None)


def kiem_tra_may():
    out = {}
    out["chrome"] = bool(tim_chrome())
    t0 = time.time()
    try:
        host = urllib.parse.urlparse(URL_MSC).hostname or "muasamcong.mof.gov.vn"
        if URL_MSC.startswith("file:"):
            out["mang"] = {"ok": True, "ms": 0}
        else:
            socket.create_connection((host, 443), timeout=4).close()
            out["mang"] = {"ok": True, "ms": int((time.time() - t0) * 1000)}
    except Exception:
        out["mang"] = {"ok": False, "ms": None}
    out["giu_thuc"] = os.name == "nt"
    tg = SETTINGS.get("telegram") or {}
    out["telegram"] = bool(tg.get("bot_token") and tg.get("chat_id"))
    return out


# ---------------- máy chủ giao diện ----------------
class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(UI_DIR), **kw)

    def log_message(self, *a):
        pass

    def end_headers(self):
        # Không cho cửa sổ giao diện giữ bản cũ của index.html sau khi cài bản mới.
        if not self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def _local_only(self):
        # chặn trang web khác gửi lệnh vào Tool Bid
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "")
        return host.startswith(("127.0.0.1", "localhost")) and (not origin or "127.0.0.1" in origin or "localhost" in origin)

    def do_GET(self):
        if self.path.startswith("/api/"):
            if not self._local_only():
                return self._json({"loi": "từ chối"}, 403)
            if self.path == "/api/state":
                with LOCK:
                    s = json.loads(json.dumps(STATE))
                s["settings"] = {k: v for k, v in SETTINGS.items() if k != "telegram"}
                s["settings"]["telegram_ok"] = bool((SETTINGS.get("telegram") or {}).get("chat_id"))
                s["license"] = ban_quyen()
                s["demo"] = DEMO
                if s.get("phan_tich"):
                    s["phan_tich"] = dict(s["phan_tich"], hang_muc=s["phan_tich"]["hang_muc"][:50])
                return self._json(s)
            if self.path == "/api/history":
                return self._json(HISTORY[:100])
            if self.path == "/api/check":
                return self._json(kiem_tra_may())
            return self._json({"loi": "không có"}, 404)
        return super().do_GET()

    def do_POST(self):
        if not self._local_only():
            return self._json({"loi": "từ chối"}, 403)
        b = self._body()
        p = self.path
        if p == "/api/browser/open":
            WORKER.q.put(("mo", None))
        elif p == "/api/browser/close":
            WORKER.q.put(("dong", None))
        elif p in ("/api/goi/mo", "/api/goi/tim"):
            if DEMO:
                return self._json({"ok": False, "message": "Bản chạy thử dùng trang giả lập, không tìm được gói trên muasamcong."})
            if STATE["running"]:
                return self._json({"ok": False, "message": "Bot đang chạy: dừng bot hoặc chờ hết phiên rồi mở gói khác."})
            if p == "/api/goi/mo":
                ma = mo_goi.chuan_ma(b.get("ma"))
                if not ma:
                    return self._json({"ok": False, "message": "Mã TBMT không đúng dạng (ví dụ IB2600633120)."})
                WORKER.q.put(("mo_goi", ma))
            else:
                so = lambda k: int(re.sub(r"\D", "", str(b.get(k) or "")) or 0)
                WORKER.q.put(("tim_goi", {"tu_khoa": str(b.get("tu_khoa") or "").strip()[:200], "khu_vuc": str(b.get("khu_vuc") or "")[:200],
                                          "gia_tu": so("gia_tu"), "gia_den": so("gia_den"), "con_han": b.get("con_han") is not False}))
        elif p == "/api/goi/huy":
            WORKER.q.put(("huy_viec", None))
        elif p == "/api/start":
            bq = ban_quyen()
            if not bq["valid"]:
                return self._json({"ok": False, "message": bq["message"]})
            WORKER.q.put(("bat_dau", b))
        elif p == "/api/cost/upload":
            try:
                raw = base64.b64decode(str(b.get("data", "")).split(",")[-1])
                if len(raw) > 5_000_000:
                    raise PTG.LoiPhanTich("File quá lớn (tối đa 5 MB).")
                kq = PTG.doc_file(raw)
            except PTG.LoiPhanTich as e:
                return self._json({"ok": False, "message": str(e)})
            except Exception:
                return self._json({"ok": False, "message": "Không đọc được file. Hãy dùng file mẫu .xlsx của Tool Bid."})
            ten = re.sub(r"[^\w.\- ]", "_", str(b.get("name") or "phan_tich.xlsx"))[:80]
            kq["ten_file"] = ten
            try:
                (DATA / "phan_tich" / (datetime.now().strftime("%Y%m%d_%H%M%S_") + ten)).write_bytes(raw)
            except Exception:
                pass
            cap_nhat(phan_tich=kq, error="")
            return self._json({"ok": True, "phan_tich": kq})
        elif p == "/api/cost/clear":
            cap_nhat(phan_tich=None)
        elif p == "/api/license/activate":
            ok, msg = LIC.activate(str(b.get("key", "")))
            return self._json({"ok": ok, "message": msg, "license": ban_quyen()})
        elif p == "/api/license/refresh":
            LIC.refresh()
            return self._json({"ok": True, "license": ban_quyen()})
        elif p == "/api/stop":
            WORKER.q.put(("dung", None))
        elif p == "/api/mode":
            cap_nhat(mode="de_xuat" if b.get("mode") == "de_xuat" else "tu_dong")
        elif p == "/api/settings":
            for k in ("ma_ban_quyen", "ten_cong_ty", "setup_done", "bat_buoc_phan_tich", "tu_dong_y_giam_gia", "tu_bam_co"):
                if k == "tu_bam_co" and k in b:
                    ManHinhMuaSamCong.tu_bam_co = bool(b[k])
                if k in b:
                    SETTINGS[k] = b[k]
            if "telegram" in b:
                SETTINGS["telegram"] = {"bot_token": str(b["telegram"].get("bot_token", "")).strip(),
                                        "chat_id": str(b["telegram"].get("chat_id", "")).strip()}
            ghi_json("cai_dat.json", SETTINGS)
        elif p == "/api/test_alert":
            return self._json({"ok": canh_bao("Tin thử từ Tool Bid. Bạn sẽ nhận cảnh báo ở đây.")})
        elif p == "/api/quit":
            def _quit():
                time.sleep(0.4)
                WORKER.q.put(("dong", None))
                time.sleep(1.5)
                giu_may_thuc(False)
                os._exit(0)
            threading.Thread(target=_quit, daemon=True).start()
        elif p == "/api/open_logs":
            if os.name == "nt":
                os.startfile(str(DATA / "nhat_ky"))  # noqa
        else:
            return self._json({"loi": "không có"}, 404)
        return self._json({"ok": True})


def cong_trong(pref):
    for port in [pref] + list(range(pref + 1, pref + 20)):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return pref


def mo_giao_dien(url):
    chrome = tim_chrome()
    if chrome:
        subprocess.Popen([chrome, f"--app={url}", "--window-size=1280,860",
                          f"--user-data-dir={DATA / 'ui-profile'}"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        webbrowser.open(url)


def dang_chay_san(port):
    """Nếu Tool Bid đã mở rồi thì chỉ hiện lại giao diện, không mở bản thứ hai.

    Bản đang chạy là bản CŨ (vừa cài đè bản mới): tắt bản cũ để chạy bản mới, trừ khi bot đang chạy phiên.
    """
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=1.5) as r:
            s = json.loads(r.read())
    except Exception:
        return False
    if s.get("version") is None:
        return False
    if s.get("version") == VERSION or s.get("running"):
        return True
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/quit", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=3).read()
    except Exception:
        pass
    for _ in range(40):                    # chờ bản cũ nhả cổng
        time.sleep(0.25)
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=0.5)
        except Exception:
            return False
    return True


def main():
    pref = int(os.environ.get("TOOLBID_PORT", 8765))
    if dang_chay_san(pref):
        mo_giao_dien(f"http://127.0.0.1:{pref}/")
        return
    port = cong_trong(pref)
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    WORKER.start()
    if not DEMO:
        LIC.start_background(lambda: STATE["running"])
    url = f"http://127.0.0.1:{port}/"
    print(f"Tool Bid {VERSION} đang chạy tại {url}  (đóng cửa sổ này để thoát)")
    if os.environ.get("TOOLBID_NO_UI") != "1":
        threading.Timer(0.5, mo_giao_dien, [url]).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
