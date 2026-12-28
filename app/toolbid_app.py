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
  TOOLBID_PHIEN, TOOLBID_TK   số phiên và mã tài khoản, do Tool Bid tự đặt khi mở thêm gói (xem nhieu_goi.py)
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

import nhan


def _E():
    """Lấy module engine (đã giải mã bằng khóa giấy phép), nạp nếu cần."""
    m = sys.modules.get("engine")
    if m is not None:
        return m
    nhan.nap_engine()
    m = sys.modules.get("engine")
    if m is not None:
        return m
    try:
        import engine  # chạy từ mã nguồn
        return engine
    except Exception:
        raise RuntimeError("Chưa kích hoạt bản quyền hợp lệ nên chưa thể chạy bot. "
                           "Vui lòng kích hoạt mã bản quyền rồi thử lại.")
from bot import HopThoaiLa, ManHinhMuaSamCong, gio_sang_epoch
from dong_ho import DongHoMayChu
import hsdt
import mo_goi
import xac_nhan_giam
from license import License
import phan_tich_gia as PTG
import base64
from nhieu_goi import BiChan, Khoa, NhieuGoi, TK_CHINH, chuan_ma

VERSION = "1.9.2"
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
nhan.nap_engine()   # nạp lõi engine bằng khóa từ giấy phép (nếu đã kích hoạt)
PHIEN = int(os.environ.get("TOOLBID_PHIEN", 0))         # 0 = Tool Bid mở bằng biểu tượng; 1, 2… = gói mở thêm
CONG_GOC = 8900 if DEMO else 8800                      # phiên thêm số n chạy ở cổng CONG_GOC + n
NG = NhieuGoi(DATA, PHIEN, os.environ.get("TOOLBID_TK", TK_CHINH), DEMO)
HO_SO = NG.ho_so(NG.tk)                                # hồ sơ Chrome + đăng nhập của tài khoản phiên này dùng
HO_SO.mkdir(parents=True, exist_ok=True)


def la_trang_thu(url):
    """Trang giả lập đi kèm (tệp trên máy) hoặc trang mẫu của bài thử tự động: chế độ chạy thử chỉ được dùng ở đây."""
    return url.startswith(("file:", "http://127.0.0.1:"))


# Cửa sổ muasamcong thường nằm sau cửa sổ Tool Bid: không cho Chrome "ru ngủ" trang nền (làm chậm đồng hồ, mạng).
CHROME_ARGS = ["--disable-background-timer-throttling", "--disable-renderer-backgrounding",
               "--disable-backgrounding-occluded-windows"]


SOM_NHAT = 0.95        # Chốt giây cuối: máy chủ không được nhận giá sớm hơn chừng này giây trước giờ đóng


CAM_TAI_LAI = 15       # còn dưới chừng này giây mà trang vẫn đọc được thì không tự tải lại


def ban_quyen():
    if DEMO:
        return {"valid": True, "state": "chay_thu", "message": "Chế độ chạy thử trên trang giả lập", "demo": True}
    LIC.nap_lai()                      # phiên khác có thể vừa kích hoạt hoặc gia hạn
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
    tmp = p.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


SETTINGS = doc_json("cai_dat.json", {"setup_done": False, "ma_ban_quyen": "", "ten_cong_ty": "",
                                     "telegram": {"bot_token": "", "chat_id": ""}})
SETTINGS.setdefault("tu_dong_y_giam_gia", True)
SETTINGS.setdefault("tu_tai_lai", True)             # muasamcong lỗi lúc bot đang chạy thì tự tải lại và vào lại gói
SETTINGS.setdefault("tu_bam_co", True)              # tự bấm "Có" khi muasamcong hỏi xác nhận chào giá
ManHinhMuaSamCong.tu_bam_co = bool(SETTINGS["tu_bam_co"])      # tự bấm Đồng ý trên hộp thoại xác nhận giảm giá
SETTINGS.setdefault("bat_buoc_phan_tich", False)   # file phân tích giá là tùy chọn
if not SETTINGS.get("pt_tuy_chon_141"):
    # Bản 1.2/1.3 lưu sẵn "bắt buộc" = True vào cai_dat.json: chuyển về tùy chọn một lần, người dùng tự bật lại nếu muốn.
    SETTINGS["bat_buoc_phan_tich"] = False
    SETTINGS["pt_tuy_chon_141"] = True
    ghi_json("cai_dat.json", SETTINGS)
(DATA / "phan_tich").mkdir(exist_ok=True)


def nap_cai_dat():
    """Cài đặt dùng chung cho mọi phiên: phiên khác vừa lưu thì đọc lại."""
    try:
        luc = (DATA / "cai_dat.json").stat().st_mtime_ns
    except OSError:
        return
    if luc != getattr(nap_cai_dat, "luc", None):
        moi = doc_json("cai_dat.json", None)
        if isinstance(moi, dict):
            SETTINGS.update(moi)
            ManHinhMuaSamCong.tu_bam_co = bool(SETTINGS.get("tu_bam_co", True))
            nap_cai_dat.luc = luc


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
    "cac_goi": [],          # các tab Chào giá đang mở mà phiên này chọn được
    "canh_bao_trung": "",   # gói đang mở đã thuộc về tài khoản khác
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
    nap_cai_dat()
    tg = SETTINGS.get("telegram") or {}
    if not (tg.get("bot_token") and tg.get("chat_id")):
        return False
    try:                                   # nhiều gói cùng chạy: tin nhắn phải nói rõ của gói nào, tài khoản nào
        if len(NG.danh_sach()["phien"]) > 1:
            with LOCK:
                ma = (STATE.get("phien") or {}).get("ma") if STATE["running"] else ""
            noi_dung = " · ".join(x for x in (NG.ten_tk(), ma) if x) + ": " + noi_dung
    except Exception:
        pass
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
        self.goi_chon = ""          # mã TBMT người dùng chọn khi cửa sổ có nhiều tab Chào giá
        self.da_ghi_chao = None     # gói đã ghi nhận là tài khoản này có giá chào
        self.viec = None         # generator tự mở / tìm gói đang chạy (mo_goi.py)
        self.tab_cho = None      # (mã, tab) đã mở nhưng còn chờ người dùng ký đơn: vẫn tính là tài khoản này đang mở gói
        self.ph = None           # generator tự tải lại trang khi muasamcong lỗi giữa phiên (mo_goi.phuc_hoi)
        self.dong_tay = False    # người dùng tự đóng cửa sổ bằng lệnh của Tool Bid: đừng tự mở lại
        self.ma_dang_mo = ""     # gói mà việc tự mở đang nhắm tới
        self.dia_chi = NG.doc_dia_chi()     # mã TBMT → địa chỉ phiên chào giá / thông báo mời thầu (của tài khoản này)
        self.chrome = None       # tiến trình Chrome do phiên này mở (None nếu gắn vào Chrome có sẵn)
        self.dang_dong = False
        self.lan_tai, self.luc_don = [], -1e9      # các lần tab chuyển trang gần đây; lần dọn đăng nhập kẹt gần nhất
        self.ls_da_doc = {}      # localStorage đọc được gần nhất của từng trang, kể cả trang đã rời đi

    # --- tiện ích ---
    def _profile(self):
        return str(HO_SO / "chrome-profile")

    # --- giữ đăng nhập muasamcong giữa các lần mở Chrome ---
    # Phiên đăng nhập (Keycloak / JSESSIONID) là cookie phiên: Chrome xóa khi cửa sổ đóng, nên lần sau phải
    # đăng nhập lại (vướng captcha). Tool Bid lưu cookie + bộ nhớ trang của muasamcong mỗi ~5 giây và nạp lại khi mở.
    def _file_phien(self):
        return HO_SO / "phien_dang_nhap.json"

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
            tmp = f.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, f)
            self._luc_luu_phien = time.monotonic()
        except Exception:
            pass

    def _nap_phien(self, page):
        """Nạp lại đăng nhập cũ cho lần tải trang ĐẦU TIÊN. Trả về hàm gỡ, gọi ngay sau lần tải đó.
        Không nạp ở các lần tải sau: phiên cũ hết hạn thì trang tự xóa rồi chuyển trang; nạp lại nữa là trang xóa và
        chuyển trang mãi, màn hình Chrome chớp liên tục khoảng 1 giây một lần."""
        go = lambda: None
        f = self._file_phien()
        try:
            if time.time() - f.stat().st_mtime > 2 * 3600:       # đăng nhập cũ quá lâu chắc chắn đã hết hạn
                return go
        except OSError:
            return go
        try:
            st = json.loads(f.read_text(encoding="utf-8"))
            ck = [c for c in st.get("cookies", []) if not c.get("expires") or c["expires"] < 0 or c["expires"] > time.time()]
            if ck:
                self.ctx.add_cookies(ck)
            ls = {o["origin"]: {i["name"]: i["value"] for i in o.get("localStorage", [])} for o in st.get("origins", [])}
            ss = st.get("session_storage") or {}
            if ls or ss:
                cdp = self.ctx.new_cdp_session(page)
                cdp.send("Page.enable")
                ma = cdp.send("Page.addScriptToEvaluateOnNewDocument", {"source": """(d => { try {
                    const a = d.ls[location.origin], b = d.ss[location.origin];
                    if (a) for (const k in a) if (localStorage.getItem(k) === null) localStorage.setItem(k, a[k]);
                    if (b) for (const k in b) if (sessionStorage.getItem(k) === null) sessionStorage.setItem(k, b[k]);
                } catch (e) {} })(""" + json.dumps({"ls": ls, "ss": ss}) + ")"})["identifier"]

                def go():
                    try:
                        cdp.send("Page.removeScriptToEvaluateOnNewDocument", {"identifier": ma})
                        cdp.detach()
                    except Exception:
                        pass
        except Exception as e:
            ghi_log("Không nạp được phiên đăng nhập cũ", str(e).splitlines()[0][:160], True)
        return go

    # ---- trang tự tải lại mãi (đăng nhập hỏng còn nằm trong Chrome): nhận ra và dọn ----
    def _canh_tab(self, pg):
        def ghi(fr):
            if fr == pg.main_frame and fr.url.startswith(("http://", "https://")):
                self.lan_tai.append((time.monotonic(), pg, fr.url.split("?")[0].split("#")[0]))
        pg.on("framenavigated", ghi)

    def _chan_lap(self):
        """Một tab tải đi tải lại cùng một địa chỉ từ 10 lần trong 25 giây: xóa đăng nhập muasamcong đang kẹt, mở lại trang sạch.
        Dọn rồi mà vẫn lặp thì dừng tab đó lại, không để Chrome chớp và ngốn máy."""
        now = time.monotonic()
        self.lan_tai = [x for x in self.lan_tai if now - x[0] < 25]
        dem = {}
        for _, pg, url in self.lan_tai:
            dem[(pg, url)] = dem.get((pg, url), 0) + 1
        tab = next((pg for (pg, _), n in dem.items() if n >= 10 and not pg.is_closed()), None)
        if not tab or not self.ctx:
            return
        if self.rules and not self.ph and now - getattr(self, "t_doc", (0, 0))[1] < 5:
            return                             # bot vẫn đọc được màn hình Chào giá: đừng đụng vào
        goc = {"/".join(url.split("/")[:3]) for _, pg, url in self.lan_tai if pg == tab}
        self.lan_tai = []
        if now - self.luc_don < 300:
            tab.goto("about:blank")
            chu = "Trang muasamcong vẫn tự tải lại dù đã xóa đăng nhập cũ, Tool Bid đã dừng tab đó. Hãy tắt VPN nếu đang bật rồi mở lại muasamcong."
            cap_nhat(error=chu)
            ghi_log("Đã dừng tab tự tải lại", chu, True)
            return
        self.luc_don = now
        moi = self.ctx.new_page()              # tab mới: bộ nhớ tạm của tab cũ mất theo tab cũ
        tab.close()
        cdp = self.ctx.new_cdp_session(moi)
        for g in goc:
            cdp.send("Storage.clearDataForOrigin", {"origin": g, "storageTypes": "cookies,local_storage,indexeddb,cache_storage,service_workers"})
        cdp.detach()
        may = {urllib.parse.urlparse(g).hostname for g in goc}
        for d in {c["domain"] for c in self.ctx.cookies() if any(("." + h).endswith("." + c["domain"].lstrip(".")) for h in may)}:
            self.ctx.clear_cookies(domain=d)
        self.ls_da_doc = {}
        self._file_phien().unlink(missing_ok=True)
        chu = "Đăng nhập cũ bị kẹt làm trang muasamcong tự tải lại liên tục. Tool Bid đã xóa đăng nhập đó, bạn đăng nhập lại nhé."
        ghi_log("Đã dọn đăng nhập bị kẹt", chu, True)
        self._ghi_mo_goi("trang tự tải lại liên tục, đã xóa đăng nhập: " + ", ".join(sorted(goc)))
        cap_nhat(error=chu)
        self._ve_trang_dau(moi)

    def _dua_len_tu_dong(self, tab=None):
        """Tool Bid tự đưa cửa sổ lên (cần đăng nhập, captcha, vào xong gói). Thu nhỏ rồi phóng to làm màn hình chớp:
        tối đa 1 lần mỗi phút, trong lúc đó chỉ chọn tab."""
        if time.monotonic() - getattr(self, "_luc_dua_len", -1e9) < 60:
            if tab:
                tab.bring_to_front()
            return
        self._luc_dua_len = time.monotonic()
        self._dua_len_truoc(tab)

    def _dua_len_truoc(self, tab=None):
        """Đưa cửa sổ Chrome của Tool Bid lên trên cùng (bring_to_front chỉ chọn tab, không nổi cửa sổ trên Windows)."""
        pg = tab or (self.ctx.pages[-1] if self.ctx.pages else self.ctx.new_page())
        for p in ([] if tab else self.ctx.pages):
            if p.url.startswith(("http://", "https://", "file:")):
                pg = p
        mh = getattr(self, "page_mh", None) if self.rules else None if tab else self._tim_tab_chao_gia()[0]
        if mh and not mh.page.is_closed():
            pg = mh.page                       # cửa sổ có nhiều gói: hiện đúng tab của gói này
        pg.bring_to_front()
        if HEADLESS:
            return
        try:
            cdp = self.ctx.new_cdp_session(pg)
            wid = cdp.send("Browser.getWindowForTarget")["windowId"]
            if not (NG.chrome_con_nguoi_dung() and NG.goi_phien_khac_dang_chay()):   # đừng thu nhỏ khi bot khác đang chạy ở đó
                cdp.send("Browser.setWindowBounds", {"windowId": wid, "bounds": {"windowState": "minimized"}})
            cdp.send("Browser.setWindowBounds", {"windowId": wid, "bounds": {"windowState": "maximized"}})
            cdp.detach()
        except Exception:
            pass

    # Chrome cho muasamcong được mở như Chrome BÌNH THƯỜNG (không qua chế độ tự động hóa của Playwright, vốn làm
    # reCAPTCHA đăng nhập hỏi mãi không qua). Chrome chạy với hồ sơ riêng của Tool Bid và cổng gỡ lỗi chỉ nghe
    # trên 127.0.0.1; Tool Bid gắn vào sau qua CDP. Người dùng tự đăng nhập, tự giải captcha như trên Chrome thường.
    def _cong_cdp(self):
        f = HO_SO / "cdp_port.txt"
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
            self.chrome = subprocess.Popen([chrome, f"--user-data-dir={self._profile()}", f"--remote-debugging-port={cong}",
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
        NG.khoa_chrome.giu(cho=2)              # báo cho phiên cùng tài khoản: cửa sổ này đang có người dùng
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
                k = Khoa(HO_SO / "mo_chrome.lock")      # hai phiên cùng tài khoản mở một lúc: chỉ một phiên mở Chrome
                k.giu(cho=20)
                try:
                    moi = self._mo_chrome_thuong()
                finally:
                    k.nha()
        except Exception as e:
            self.ctx = None
            NG.khoa_chrome.nha()
            cap_nhat(browser="dong", error="Không mở được Google Chrome: " + str(e).splitlines()[0])
            return
        self.lan_tai = []
        for p in self.ctx.pages:
            self._canh_tab(p)
        self.ctx.on("page", self._canh_tab)
        try:                                   # trang đã rời đi từ trước (vd trang đăng nhập): giữ lại, đừng ghi đè mất
            for o in json.loads(self._file_phien().read_text(encoding="utf-8")).get("origins", []):
                self.ls_da_doc.setdefault(o["origin"], o.get("localStorage", []))
        except Exception:
            pass
        if moi:
            pages = [p for p in self.ctx.pages if not p.url.startswith(("chrome://", "chrome-extension://", "devtools://"))]
            page = pages[0] if pages else self.ctx.new_page()
            go_phien_cu = self._nap_phien(page)
            self._ve_trang_dau(page)
            go_phien_cu()
        elif PHIEN and not self._tim_tab_chao_gia()[0]:
            self._ve_trang_dau(self.ctx.new_page())       # cùng tài khoản, thêm gói: mở tab mới, giữ nguyên tab gói kia
        cap_nhat(browser="mo")
        self._dua_len_truoc()

    @staticmethod
    def _ve_trang_dau(page):
        url = URL_MSC
        if DEMO and url.startswith("file:"):              # trang giả lập: mỗi tab một mã gói khác nhau
            url += ("&" if "?" in url else "?") + f"ma=IB9{int(time.time() * 10) % 10 ** 9:09d}"
        try:
            page.goto(url, timeout=30000)
        except Exception as e:
            ghi_log("Không mở được trang", str(e).splitlines()[0], True)

    def _dong(self, dong_chrome=True, het=False):
        if not het and NG.chrome_con_nguoi_dung():
            dong_chrome = False                # phiên khác cùng tài khoản còn đang dùng cửa sổ này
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
        NG.khoa_chrome.nha()
        cap_nhat(browser="dong", detected=None, hsdt=None, cac_goi=[], canh_bao_trung="")

    @staticmethod
    def _ma_goi(mh):
        """Mã TBMT của gói trên lần đọc màn hình gần nhất ('' nếu trang không hiện mã)."""
        m = re.search(r"(IB\d{6,14})\s*-\s*([^\n|]+)", getattr(mh, "van_ban", "") or "")
        return m.group(1) if m else ""

    def _tim_tab_chao_gia(self, ma=None):
        """Tìm trong các tab của cửa sổ Tool Bid tab đang ở màn hình Chào giá.

        ma: chỉ nhận tab của đúng gói này (khi bot đang chạy). Không có ma: bỏ qua tab của gói mà phiên khác đang chạy,
        ưu tiên gói người dùng chọn."""
        if not self.ctx:
            return None, None
        thay, ban = [], (set() if ma is not None else NG.goi_phien_khac_dang_chay())
        for pg in reversed(self.ctx.pages):
            try:
                mh = ManHinhMuaSamCong(pg, {})
                snap = mh.chup()
            except Exception:
                continue
            m = self._ma_goi(mh)
            if ma is not None:
                if m == ma:
                    return mh, snap
            elif not (m and m in ban):
                thay.append((mh, snap, m))
        if ma is not None:
            return None, None
        cap_nhat(cac_goi=[m for _, _, m in thay if m])
        if not thay:
            return None, None
        cu = (STATE["detected"] or {}).get("ma") if NG.chrome_con_nguoi_dung() else ""   # phiên khác vừa mở gói của nó: đừng nhảy theo
        mh, snap, _ = next((x for m in (self.goi_chon, cu) if m for x in thay if x[2] == m), thay[0])
        return mh, snap

    def _dung_goi(self):
        """Tab bot đang điều khiển còn đúng gói của phiên không. Trang tạm thời không hiện mã thì xét địa chỉ trang."""
        ma, m = self.ma_phien, self._ma_goi(self.page_mh)
        if m:
            if m == ma:
                self.url_phien = self.page_mh.page.url
            return m == ma
        return not ma or self.page_mh.page.url == self.url_phien

    def _chac_dung_goi(self):
        """Đọc lại ngay trước khi bấm Chào giá: tab có thể vừa bị chuyển sang gói khác trong lúc điền giá."""
        try:
            self.page_mh.chup()
        except Exception:
            pass                               # đọc trượt một lần không được làm lỡ giờ chốt; mã gói vẫn xét ở dưới
        if not self._dung_goi():
            raise RuntimeError(f"Tab vừa chuyển sang gói {self._ma_goi(self.page_mh) or 'khác'}: không bấm Chào giá")

    def _ghi_nhan_da_chao(self, ma, snap):
        """Tài khoản có giá chào ở gói này (kể cả người tự chào tay): ghi lại để tài khoản khác không vào cùng gói."""
        if not ma or snap.gia_cua_toi is None:
            cap_nhat(canh_bao_trung="")
            return
        if self.da_ghi_chao == ma:
            return
        try:
            khac = NG.da_chao(ma)
        except Exception:
            return                             # bận ghi: nhịp sau thử lại, không làm lỡ nhịp chào giá
        if khac:
            cap_nhat(canh_bao_trung=f"Gói {ma} đã do {khac} chào. Hai tài khoản không được chào cùng một gói (rủi ro "
                                    "thông thầu): Tool Bid không chạy bot cho gói này ở đây.")
        else:
            self.da_ghi_chao = ma
            cap_nhat(canh_bao_trung="")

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
        nap_cai_dat()
        if not SETTINGS.get("tu_dong_y_giam_gia") or not NG.la_phien_dau():
            return
        for pg in list(self.ctx.pages if self.ctx else []):
            try:
                da = xac_nhan_giam.thu_bam(pg)
            except Exception:
                continue
            if da:
                ghi_log("Đồng ý giảm giá", "Tool Bid đã bấm Đồng ý: " + da)

    def _thong_tin_goi(self, mh, snap):
        text = getattr(mh, "van_ban", "") or ""        # cùng lần đọc với snap: mã gói và giá luôn khớp nhau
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
        if ma:
            try:                               # chặn hai tài khoản cùng gói ngay từ đây, trước khi mở trang nào
                NG.danh_dau_mo(STATE["cac_goi"], them=ma)
            except BiChan as e:
                bao("loi", str(e))
                return
            self.ma_dang_mo, self.goi_chon = ma, ma      # phiên này theo đúng gói vừa mở, không nhảy sang tab gói khác
        bao("dang", "Đang mở cửa sổ muasamcong…")
        if loai == "tim":
            cap_nhat(tim=None)
        if not self.ctx:
            self._mo()
        if not self.ctx:
            bao("loi", STATE["error"] or "Không mở được cửa sổ muasamcong.")
            return
        cap_nhat(error="")
        self.dia_chi = {**NG.doc_dia_chi(), **self.dia_chi}
        m = mo_goi.MoGoi(self.ctx, URL_MSC, bao, self._ghi_mo_goi, self._dua_len_tu_dong, self.dia_chi, NG.goi_phien_khac_dang_chay)
        self.viec = m.mo(ma) if loai == "mo" else m.tim(arg, lambda ds, n: cap_nhat(tim={"ds": ds, "da_doc": n}))
        self.viec_bao, self.mo_giup = bao, m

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
            self.viec, self.ma_dang_mo = None, ""
            if chu:
                self.viec_bao("loi", chu)

    def _buoc_viec(self):
        """Chạy một bước của việc đang làm. Trả về thời gian nghỉ."""
        try:
            if self.ma_dang_mo:
                NG.duoc_mo(self.ma_dang_mo)    # tài khoản khác có thể vừa vào gói này bằng tay
            return next(self.viec)
        except StopIteration:
            self._luu_dia_chi()
            if self.ma_dang_mo:
                self.tab_cho = (self.ma_dang_mo, getattr(self.mo_giup, "_dich", None))
        except BiChan as e:
            self.viec.close()
            self.viec_bao("loi", str(e))
        except mo_goi.LoiMoGoi as e:
            self.viec_bao("loi", str(e))
        except Exception as e:
            self._ghi_mo_goi("lỗi: " + str(e).splitlines()[0][:300])
            self.viec_bao("loi", "Không làm tiếp được: " + (str(e).splitlines() or [""])[0][:160])
        self.viec, self.ma_dang_mo = None, ""
        return 0.3

    def _luu_dia_chi(self):
        try:
            self.dia_chi = NG.ghi_dia_chi(self.dia_chi)
        except Exception:
            pass                               # chỉ là lối tắt cho lần sau: không ghi được thì lần sau tìm lại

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
        cho = chuan_ma(rules.get("ma"))
        if mh and cho and cho != self._ma_goi(mh):
            cap_nhat(error=f"Giá sàn vừa nhập là cho gói {cho}, nhưng tab Chào giá đang mở gói "
                           f"{self._ma_goi(mh) or 'không đọc được mã'}. Kiểm tra lại rồi bật bot.")
            return
        if not mh:
            cap_nhat(error="Chưa thấy tab Chào giá trong cửa sổ muasamcong của Tool Bid.")
            return
        if DEMO and not la_trang_thu(mh.page.url):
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
        r = _E().Rules(gia_san=gia_san, so_buoc_giam=int(rules.get("so_buoc_giam", 1)),
                  bat_dau_truoc_ket_thuc_giay=int(rules.get("bat_dau_truoc_ket_thuc_giay", 0)),
                  chot_cuoi_giay=int(rules.get("chot_cuoi_giay", 5)),
                  so_lan_bid_toi_da=int(rules.get("so_lan_bid_toi_da", 100)),
                  khoang_nghi_giay=float(rules.get("khoang_nghi_giay", 1.5)),
                  che_do=rules.get("che_do", "tu_dong"))
        if r.gia_san > snap.gia_tran:
            cap_nhat(error="Giá sàn cao hơn giá trần.")
            return
        try:
            NG.giu_goi(info["ma"])             # mỗi gói một bot, một tài khoản
        except BiChan as e:
            cap_nhat(error=str(e))
            return
        try:
            self._chay_phien(rules, r, mh, snap, info, pt)
        finally:
            if not self.rules:                 # không bật được bot: trả gói lại
                NG.nha_goi()

    def _chay_phien(self, rules, r, mh, snap, info, pt):
        # ---- chế độ Chốt giây cuối ----
        self.chot = None
        if rules.get("kieu") == "chot":
            # Mức chốt: xuống sát giá sàn nhất, hoặc thấp hơn giá thấp nhất đúng N bước. Con số tính lại tới sát giờ chốt.
            so_buoc = max(1, int(rules.get("chot_so_buoc") or 1)) if rules.get("muc_chot") == "buoc" else None
            gia_chot = _E().gia_theo_buoc(snap, r, so_buoc)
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
            self.chot = {"gia": gia_chot, "so_buoc": so_buoc, "truoc": min(SOM_NHAT - 0.05, max(0.15, truoc)),
                         "giu_hang": bool(rules.get("giu_hang_truoc_chot")), "da_dien": False, "da_chot": False,
                         "tick_lo": None, "tick_hi": None, "prev": None, "t_prev": None, "tre": None,
                         "gio_dong_nhap": gio_dong, "gio_dong_trang": mh.doc_gio_dong() if hasattr(mh, "doc_gio_dong") else None,
                         "dong_ho": dh, "da_dong_bo_lai": False, "nguon_bao": None}
            r.bat_dau_truoc_ket_thuc_giay, r.chot_cuoi_giay = 0, 0
        self.ma_phien, self.url_phien, self.bao_lac = info["ma"], mh.page.url, False
        self._ghi_nhan_da_chao(info["ma"], snap)
        self.st, self.page_mh = _E().State(), mh
        self.ph, self.mat_tu, self.khong_o_tu, self.dh_trang, self.loi_chao = None, None, None, None, 0
        self.lan_tai_cuoi, self.luc_xem_o, self.luc_mo_lai, self.dong_tay = -1e9, 0.0, -1e9, False
        self.het_uoc = time.monotonic() + snap.con_lai_giay
        mh.ma_goi = info["ma"]          # trước mỗi lần bấm, kiểm tra tab vẫn là gói này
        self.vua_chao = None
        self.bao_san, self.lan_vuot_truoc, self.de_xuat_cuoi, self.last_snap = False, None, None, snap
        ten = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + (info["ma"] or f"phien{PHIEN}")
        self.csv = (DATA / "nhat_ky" / f"{ten}.csv").open("w", encoding="utf-8-sig")
        self.csv.write("thoi_gian,con_lai_s,gia_thap_nhat,gia_cua_toi,hang,hanh_dong,gia,ly_do\n")
        self.rules = r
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
            ghi_log("Chốt giây cuối", "im lặng tới cuối phiên rồi chốt "
                    + ("xuống sát giá sàn nhất theo bước" if so_buoc is None else f"thấp hơn giá thấp nhất {so_buoc} bước")
                    + (" (lúc này là " + f"{gia_chot:,}".replace(",", ".") + " đ)" if gia_chot else "")
                    + f" để hệ thống nhận khoảng {self.chot['truoc']:.2f} giây trước giờ đóng")
        canh_bao(f"Bắt đầu phiên {info['ma']}. Giá sàn {r.gia_san:,} đ".replace(",", "."))

    def _ket_thuc(self, snap, ly_do):
        r = self.rules
        hang = snap.thu_hang if snap else None
        gia = snap.gia_cua_toi if snap else None
        with LOCK:
            phien = dict(STATE.get("phien") or {})
            n_bid, n_vuot = STATE["n_bid"], STATE["n_vuot"]
        kq = dict(phien, tai_khoan=NG.ten_tk(), ket_thuc=datetime.now().isoformat(timespec="seconds"), hang=hang, gia_cuoi=gia,
                  gia_san=r.gia_san, n_bid=n_bid, n_vuot=n_vuot, ly_do=ly_do,
                  lai_du_kien=PTG.lai_tai_gia(phien.get("phan_tich"), gia))
        try:
            NG.ghi_lich_su(kq)
        except Exception as e:
            ghi_log("Không ghi được lịch sử", str(e)[:160], True)
        if self.csv:
            self.csv.close()
            self.csv = None
        giu_may_thuc(False)
        if getattr(self, "chot", None) and self.chot.get("dong_ho"):
            self.chot["dong_ho"].dung()
        self.rules = None
        if self.ph:
            self.ph.close()
            self.ph = None
        if n_bid:
            try:
                NG.da_chao(self.ma_phien)
            except Exception:
                pass
        NG.nha_goi()
        msg = (f"Kết thúc phiên {phien.get('ma','')}: hạng {hang or '–'}, giá " + f"{gia:,}".replace(",", ".") + " đ"
               if gia else f"Kết thúc phiên {phien.get('ma','')}: chưa có giá chào")
        ghi_log("Kết thúc", msg, hang != 1)
        canh_bao(msg)
        cap_nhat(running=False, result=kq, act=("Giữ hạng 1 đến hết phiên" if hang == 1 else msg),
                 dot="xam", why=ly_do)

    def _mot_nhip(self):
        r, st = self.rules, self.st
        nap_cai_dat()                          # đổi "Tự bấm Có" ở gói khác thì bot này cũng theo ngay
        if self.ph:
            return self._buoc_phuc_hoi()
        doi_goi = False
        t_doc0 = time.monotonic()
        try:
            snap = self.page_mh.chup()
            self.t_doc = (t_doc0, time.monotonic())
            if not self._dung_goi():
                doi_goi = True                 # trang vẫn chạy nhưng là gói khác: người dùng tự chuyển, không giành tab
                raise RuntimeError(f"Tab đã chuyển sang gói {self._ma_goi(self.page_mh) or 'khác'}. Mở lại gói {self.ma_phien} để bot chạy tiếp.")
        except Exception as e:
            t_doc0 = time.monotonic()
            mh, snap = self._tim_tab_chao_gia(self.ma_phien)
            last = getattr(self, "last_snap", None)
            if not mh and last and self._con_uoc() <= 0:
                self._ket_thuc(last, "Hết thời gian chào giá")
                return 1.0
            if not mh and not doi_goi and SETTINGS.get("tu_tai_lai", True):
                self.mat_tu = self.mat_tu or time.monotonic()
                con = self._con_uoc()
                if time.monotonic() - self.mat_tu < 1.2:       # trang có thể đang tự vẽ lại: chờ một nhịp ngắn
                    return 0.1
                if con > mo_goi.CON_NHIEU and time.monotonic() - self.lan_tai_cuoi < 15:
                    # Vừa tải lại xong đã hỏng tiếp: còn nhiều giờ thì đợi, không tải dồn dập làm Chrome chớp liên tục.
                    cap_nhat(dot="cam", act="muasamcong chưa ổn định, bot chờ rồi thử lại", why=str(e).splitlines()[0][:160])
                    return 0.5
                if con > 4 and not (self.ctx is None and (self.dong_tay or con < 20)):
                    self._bat_phuc_hoi("không đọc được màn hình Chào giá")
                    return 0.0
            if not mh:
                st.loi = getattr(st, "loi", 0) + 1
                cap_nhat(dot="do", act="Không đọc được màn hình Chào giá của gói này, bot tạm ngưng chào", why=str(e).splitlines()[0][:160])
                if st.loi == 5:
                    canh_bao("MẤT MÀN HÌNH CHÀO GIÁ – vào xử lý tay ngay!")
                    ghi_log("Cảnh báo", "không đọc được màn hình 5 lần liên tiếp", True)
                return 1.0
            mh.ma_goi = getattr(self.page_mh, "ma_goi", "")
            self.page_mh = mh
            self.t_doc = (t_doc0, time.monotonic())
        st.loi, self.mat_tu = 0, None
        self.last_snap = snap
        self.het_uoc = time.monotonic() + snap.con_lai_giay
        ly_do = self._trang_hong(snap)
        if ly_do:
            self._bat_phuc_hoi(ly_do)
            return 0.0
        if self._con_uoc() < -5:                # đồng hồ trên trang đứng luôn cho tới quá giờ đóng
            self._ket_thuc(snap, "Hết giờ, đồng hồ trên trang đã đứng: xem lại giá và hạng trên muasamcong")
            return 1.0
        self._ghi_nhan_da_chao(self.ma_phien, snap)
        with LOCK:
            ph = (STATE.get("phien") or {}).get("phan_tich")
            STATE["lai"] = PTG.lai_tai_gia(ph, snap.gia_cua_toi) if ph else None
        if self.lan_vuot_truoc is not None and snap.thu_hang and snap.thu_hang > 1 and self.lan_vuot_truoc == 1:
            with LOCK:
                STATE["n_vuot"] += 1
            ghi_log("Bị vượt", f"giá thấp nhất mới {snap.gia_thap_nhat:,} đ".replace(",", "."), True)
        self.lan_vuot_truoc = snap.thu_hang
        r.che_do = STATE["mode"]
        vua = getattr(self, "vua_chao", None)          # (giá, lúc) vừa chào xong: trang chưa kịp cập nhật giá của mình thì
        if vua and not self.chot and time.monotonic() - vua[1] < 1.0 and (snap.gia_cua_toi is None or snap.gia_cua_toi > vua[0]):
            return 0.03                                # khoan tính tiếp, kẻo tự hạ thêm một bước thừa
        # Trang đang cập nhật dở: hạng đã đổi mà giá thấp nhất chưa đổi. Đọc lại ngay kẻo chào thiếu; quá 0,15 giây thì là
        # bằng giá người chào trước, tính như thường.
        if (snap.thu_hang or 0) > 1 and snap.gia_cua_toi and snap.gia_thap_nhat and snap.gia_thap_nhat >= snap.gia_cua_toi:
            self.lech_tu = getattr(self, "lech_tu", None) or time.monotonic()
            if time.monotonic() - self.lech_tu < 0.15:
                return 0.01
        else:
            self.lech_tu = None
        if vua and time.monotonic() - vua[1] < 3 and hasattr(self.page_mh, "dong_hop_thanh_cong"):
            self.page_mh.dong_hop_thanh_cong()         # hộp chúc mừng của lần chào vừa rồi hiện muộn
        d = _E().quyet_dinh(snap, r, st, time.monotonic())
        if self.csv:
            self.csv.write(f"{datetime.now().isoformat(timespec='milliseconds')},{snap.con_lai_giay:.1f},"
                           f"{snap.gia_thap_nhat or ''},{snap.gia_cua_toi or ''},{snap.thu_hang or ''},"
                           f"{d.hanh_dong},{d.gia or ''},\"{d.ly_do}\"\n")
        info = self._thong_tin_goi(self.page_mh, snap) if int(time.time()) % 5 == 0 and d.hanh_dong != "bid" and snap.con_lai_giay > 4 else None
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
                self.vua_chao = (d.gia, st.lan_bid_cuoi)
                self.loi_chao = 0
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
                self.loi_chao += 0 if str(e).startswith("Hệ thống báo") else 1
                ghi_log("Lỗi chào giá", f"[bản {VERSION}] " + str(e).splitlines()[0][:200], True)
                canh_bao(f"LỖI CHÀO GIÁ {d.gia:,} đ – kiểm tra ngay".replace(",", "."))
        gan_het = r.chot_cuoi_giay and snap.con_lai_giay <= r.chot_cuoi_giay + 10
        if snap.con_lai_giay <= 4:
            return self._nghi_doi(0.05)       # giây cuối: đọc liên tục, bị vượt là chào lại ngay
        return self._nghi_doi(0.25 if gan_het else 0.4)

    def _nghi_doi(self, giay):
        """Nghỉ giữa hai lần đọc nhưng vẫn canh trang: giá hoặc hạng đổi thì đọc lại ngay. Có lệnh mới (vd Dừng) cũng thôi chờ."""
        het = time.monotonic() + giay
        try:
            while self.q.empty() and (con := het - time.monotonic()) > 0.004:
                if self.page_mh.cho_doi(min(con, 0.1)):
                    break
        except Exception:                      # trang đang tải lại: nghỉ như thường, nhịp sau đọc lại
            return max(0.0, het - time.monotonic())
        return 0.0

    # ---------------- muasamcong lỗi giữa phiên: tự tải lại ----------------
    def _con_uoc(self):
        """Số giây còn lại của phiên, tính tiếp được cả khi không đọc được trang."""
        return getattr(self, "het_uoc", 0) - time.monotonic()

    def _trang_hong(self, snap):
        """Trang vẫn đọc được nhưng không chào được: đồng hồ đứng, mất ô nhập giá, chào lỗi liên tiếp. Trả về lý do cần tải lại.
        Sát giờ đóng thì không tải lại: trang còn đọc được, tải lại có thể lỡ lượt chào."""
        now, n = time.monotonic(), snap.con_lai_giay
        if self.dh_trang is None or self.dh_trang[0] != n:
            self.dh_trang = (n, now)
        elif now - self.dh_trang[1] > 2:
            # Đồng hồ đứng thì số giây còn lại trên trang là số cũ: trừ đi phần đã đứng.
            self.het_uoc = self.dh_trang[1] + n
        if not SETTINGS.get("tu_tai_lai", True) or n <= CAM_TAI_LAI or now - self.lan_tai_cuoi < 45:
            return ""
        c = self.chot
        if c and (c["da_dien"] or c["da_chot"]):
            return ""
        if now - self.dh_trang[1] > 6:
            return "đồng hồ trên trang đứng yên" if self._con_uoc() > CAM_TAI_LAI else ""
        if self.loi_chao >= 2:
            return "chào giá lỗi liên tiếp"
        if now - self.luc_xem_o > 2 and hasattr(self.page_mh, "co_o_gia"):
            self.luc_xem_o = now
            if self.page_mh.co_o_gia():
                self.khong_o_tu = None
            else:
                self.khong_o_tu = self.khong_o_tu or now
        return "không thấy ô nhập giá" if self.khong_o_tu and now - self.khong_o_tu > 4 else ""

    def _bat_phuc_hoi(self, ly_do):
        self.ly_do_ph, self.luc_ph, self.lan_tai_cuoi = ly_do, time.monotonic(), time.monotonic()
        ghi_log("muasamcong lỗi", f"{ly_do}, Tool Bid tự tải lại và vào lại gói {self.ma_phien}, còn {max(0, self._con_uoc()):.0f} giây", True)
        canh_bao(f"muasamcong lỗi ({ly_do}): Tool Bid đang tự tải lại trang")
        self.ph = self._phuc_hoi()

    def _phuc_hoi(self):
        """Generator, mỗi bước nhường luồng để vẫn nhận lệnh Dừng. Trả về tab đang ở màn hình Chào giá."""
        def bao(trang_thai, chu):
            if trang_thai == "can_ban" and getattr(self, "bao_ph", None) != (self.luc_ph, chu):
                self.bao_ph = (self.luc_ph, chu)
                ghi_log("Cần bạn làm ngay", chu, True)
                canh_bao("CẦN BẠN LÀM NGAY: " + chu)
            cap_nhat(dot="do" if trang_thai == "can_ban" else "cam",
                     act="Cần bạn đăng nhập lại" if trang_thai == "can_ban" else "muasamcong lỗi, đang tự tải lại", why=chu)
        if self.ctx is None:
            while self.ctx is None:
                # Còn nhiều giờ: tự mở lại 1 lần (phòng khi Chrome hỏng), người dùng đóng nữa thì thôi, 10 phút sau mới thử lại.
                if self._con_uoc() > mo_goi.CON_NHIEU and time.monotonic() - self.luc_mo_lai < 600:
                    bao("can_ban", "Cửa sổ muasamcong đã đóng. Bấm Hiện cửa sổ muasamcong để bot chạy tiếp, hoặc Dừng khẩn cấp để tắt bot.")
                elif time.monotonic() - self.luc_mo_lai > 15:
                    self.luc_mo_lai = time.monotonic()
                    bao("dang", "Cửa sổ muasamcong đã đóng, đang mở lại…")
                    self._mo()
                yield 0.5
            cap_nhat(error="")
        pg = self.page_mh.page
        try:
            pg = pg if pg in self.ctx.pages else None
        except Exception:
            pg = None
        m = mo_goi.MoGoi(self.ctx, URL_MSC, bao, self._ghi_mo_goi, self._dua_len_tu_dong, self.dia_chi, NG.goi_phien_khac_dang_chay)
        return (yield from m.phuc_hoi(self.ma_phien, pg, self.url_phien, self._con_uoc))

    def _buoc_phuc_hoi(self):
        if self._con_uoc() <= 0:
            self.ph.close()
            self.ph = None
            self._ket_thuc(self.last_snap, "Hết giờ khi muasamcong đang lỗi: xem lại giá và hạng trên trang")
            return 1.0
        try:
            return next(self.ph)
        except StopIteration as e:
            mh = ManHinhMuaSamCong(e.value, {})
            mh.ma_goi = self.ma_phien
            self.page_mh, self.url_phien = mh, e.value.url
            if self.chot:                      # ô giá đã trống lại: điền lại trước giờ chốt
                self.chot["da_dien"] = self.chot["da_kiem_tra"] = False
            ghi_log("Đã vào lại màn hình Chào giá", f"sau {time.monotonic() - self.luc_ph:.1f} giây, bot chạy tiếp")
            canh_bao("Đã vào lại màn hình Chào giá, bot chạy tiếp")
        except Exception as e:                 # vd Chrome vừa đóng, hoặc chờ đăng nhập quá lâu: thử lại từ đầu
            self._ghi_mo_goi("phục hồi: " + (str(e).splitlines() or [""])[0][:200])
            self.ph = None if self.dong_tay else self._phuc_hoi()
            return 10.0 if self._con_uoc() > mo_goi.CON_NHIEU else 1.0
        self.ph, self.mat_tu, self.khong_o_tu, self.dh_trang, self.loi_chao = None, None, None, None, 0
        self.lan_tai_cuoi = time.monotonic()
        return 0.0

    # ---------------- Chốt giây cuối ----------------
    def _cap_nhat_tick(self, snap):
        """Mỗi lần đọc đồng hồ trang còn tối đa N giây (chup() đã cộng 1 vì trang làm tròn xuống), đọc xong lúc t1  →  giờ đóng ≤ t1 + N.
        Lấy giá trị nhỏ nhất qua nhiều lần đọc. Chiều kia chỉ biết giờ đóng > mốc đó − 1 giây: số trên trang có thể cũ,
        vì trang chỉ vẽ lại đồng hồ mỗi 0,25–1 giây. Tính theo time.monotonic()."""
        c = self.chot
        t0, t1 = getattr(self, "t_doc", (time.monotonic(), time.monotonic()))
        n = snap.con_lai_giay
        if n is None or n <= 0:
            return
        if c["tick_hi"] is None or t0 + n - 1 > c["tick_hi"] + 1.2:
            c["tick_hi"] = t1 + n                     # lần đầu, hoặc đồng hồ trang nhảy bất thường (gia hạn) → làm lại
        else:
            c["tick_hi"] = min(c["tick_hi"], t1 + n)
        c["tick_lo"] = c["tick_hi"] - 1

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
        if lech is not None:
            s_hi = hi + lech
            phut = round(s_hi / 60) * 60
            if -1.2 <= s_hi - phut <= 0.98:                   # phiên thường đóng tròn phút (vd 14:00:00)
                return phut - lech, ss, "đồng hồ trang, làm tròn phút theo giờ máy chủ"
            return math.floor(s_hi + max(0.1, ss)) - lech, ss, "đồng hồ trang, tròn giây theo giờ máy chủ"
        # Không có giờ máy chủ: giờ đóng nằm đâu đó trong 1 giây [hi − 1, hi]; lấy giữa để không lỡ giờ mà vẫn trong giây cuối.
        return hi - 0.5, 0.0, "đồng hồ trang (chưa có giờ máy chủ, sai tới ±0,5 giây)"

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
        # Giờ máy chủ đo chưa chắc, hoặc mạng chập chờn, thì bấm sớm thêm một chút để không lỡ giờ, nhưng dù sai số lệch
        # về phía nào thì máy chủ vẫn nhận trong 1 giây cuối.
        som = min(max(0.3, SOM_NHAT - sai), c["truoc"] + sai + (dh.dao_dong() / 2 if dh else 0.0))
        fire = end - som - mot_chieu
        if nguon != c["nguon_bao"] and left < 600 and (not dh or dh.lech() is not None or left < 30):
            c["nguon_bao"] = nguon
            ghi_log("Giờ đóng phiên", f"theo {nguon}" + (f"; {dh.mo_ta()}" if dh else ""))
        if dh and left <= 75 and not c["da_dong_bo_lai"]:
            c["da_dong_bo_lai"] = True
            dh.dong_bo_lai()                       # đo lại giờ máy chủ ngay trước giờ chốt
        if dh and left <= 8:
            dh.dung()                              # thôi hỏi giờ, nhường mạng cho lệnh chào giá
        if not c["da_chot"]:
            self._tinh_lai_gia_chot(snap)
        if c["gia"] is None and not c["da_chot"]:
            if snap.thu_hang == 1:
                cap_nhat(dot="xanh", act=f"Đang thấp nhất với {v(snap.gia_cua_toi)} đ", why="Chờ hết phiên, bị vượt thì chốt lại")
            else:
                cap_nhat(dot="do", act="Không chốt được: thấp hơn 1 bước là dưới giá sàn",
                         why=f"Giá thấp nhất {v(snap.gia_thap_nhat)} đ, giá sàn {v(self.rules.gia_san)} đ. Giá thấp nhất đổi thì bot tính lại")
            return 0.05 if left < 12 else (0.2 if left < 30 else 1.0)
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
        if c["da_dien"] and not c["da_chot"] and not c.get("da_kiem_tra") and left <= 4:
            c["da_kiem_tra"] = True                  # trang có thể đã vẽ lại ô nhập khi đối thủ chào → điền lại
            try:
                cb = self.page_mh.chuan_bi_bam(True)
                if cb.get("gia_o") != str(c["gia"]):
                    self.page_mh.dien_gia(c["gia"])
                    ghi_log("Điền lại", f"ô giá đang là '{cb.get('gia_o')}', đã điền lại {v(c['gia'])} đ")
            except Exception as e:
                ghi_log("Lỗi kiểm tra ô giá", f"[bản {VERSION}] " + str(e).splitlines()[0][:160], True)
        if c["da_dien"] and not c["da_chot"] and fire - time.monotonic() <= 1.2:
            c["da_chot"] = True
            self._ban_chot(end, fire, mot_chieu, nguon)
            return 0.05
        if not c["da_chot"]:
            cap_nhat(dot="xanh", act=f"Im lặng chờ chốt {v(c['gia'])} đ",
                     why=f"Sẽ bấm khi còn {end - fire:.2f} giây để hệ thống nhận trước giờ đóng ~{c['truoc']:.2f} giây"
                         + (f" · còn {left:.0f} giây" if left < 120 else "")
                         + (f" · {dh.mo_ta()}" if dh else ""))
        return 0.05 if left < 12 else (0.2 if left < 60 else 1.0)

    def _tinh_lai_gia_chot(self, snap, sat_gio=False):
        """Giá chốt theo giá thấp nhất vừa đọc. Trả về True nếu con số đổi (ô giá, hộp xác nhận đang mở phải làm lại).
        sat_gio: hộp đã mở sẵn, giá cũ còn thấp hơn đúng một số nguyên bước thì giữ, khỏi mất thời gian làm lại."""
        c = self.chot
        if sat_gio and c["gia"] and _E().con_dung(c["gia"], snap, self.rules):
            return False
        moi = _E().gia_theo_buoc(snap, self.rules, c["so_buoc"])
        if moi == c["gia"]:
            return False
        c["gia"], c["da_dien"], c["da_kiem_tra"] = moi, False, False
        return True

    @staticmethod
    def _cho_toi(moc):
        """Ngủ tới sát mốc rồi quay vòng vài ms cuối cho chính xác."""
        while (r := moc - time.monotonic()) > 0:
            if r > 0.03:
                time.sleep(r - 0.02)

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
        try:
            self._chac_dung_goi()
        except Exception as e:
            ghi_log("Không chốt", str(e).splitlines()[0][:160], True)
            canh_bao("KHÔNG CHỐT ĐƯỢC GIÁ: tab không còn ở đúng gói – kiểm tra ngay")
            return
        # muasamcong hỏi "Bạn có xác nhận chào giá ...?" (Không / Có): mở sẵn hộp này trước giờ bắn,
        # tới giờ chỉ bấm "Có" – chính cú bấm "Có" mới gửi giá lên máy chủ, nên giờ bắn tính theo cú bấm này.
        # Mở hộp cũng phải nằm trong 1 giây cuối: nếu trang KHÔNG hỏi xác nhận thì cú bấm mở hộp đã là gửi giá.
        # Trong lúc chờ, đọc lại giá thấp nhất và hộp liên tục: đối thủ hạ giá thì tính lại, hộp bị đóng thì mở lại.
        san, so_mo, loi_hop = None, 0, False
        kip_lam_lai = lambda: end - mot_chieu - time.monotonic() > 0.3
        self._cho_toi(end - SOM_NHAT - mot_chieu)
        while True:
            try:
                snap = mh.chup()
                cu = c["gia"]
                if self._tinh_lai_gia_chot(snap, sat_gio=True):
                    if c["gia"] is None or kip_lam_lai():
                        mh.dong_hop_xac_nhan()
                        san = None
                        if c["gia"] is None:
                            ghi_log("Chưa chốt", f"giá thấp nhất còn {v(snap.gia_thap_nhat)} đ: thấp hơn 1 bước là dưới giá sàn" if snap.thu_hang != 1
                                    else "đang thấp nhất, không tự hạ giá của mình", snap.thu_hang != 1)
                            c["da_chot"] = False       # giá thấp nhất đổi nữa thì tính lại và chốt tiếp
                            return
                        ghi_log("Đối thủ vừa hạ giá", f"giá thấp nhất {v(snap.gia_thap_nhat)} đ: đổi giá chốt từ {v(cu)} thành {v(c['gia'])} đ, "
                                f"còn {end - time.monotonic():.2f} giây")
                        mh.dien_gia(c["gia"])
                        c["da_dien"] = True
                        cb = mh.chuan_bi_bam(False)
                    else:
                        c["gia"], c["da_dien"] = cu, True      # không kịp làm lại hộp: gửi giá đã chuẩn bị (vẫn không dưới giá sàn)
            except Exception as e:
                if not c.get("bao_doc_lai"):
                    c["bao_doc_lai"] = True
                    ghi_log("Không đọc lại được giá lúc chốt", f"[bản {VERSION}] " + str(e).splitlines()[0][:160], True)
            gia = str(c["gia"])
            if san:
                try:
                    toa = mh.nut_co_dang_mo(c["gia"])
                except Exception:
                    toa = san[1]
                if toa:
                    san = (san[0], toa, san[2])
                elif mh.da_chao_thanh_cong():
                    san = ("da_chao", "")
                    break
                else:
                    san = None
                    ghi_log("Hộp xác nhận bị đóng", f"mở lại, còn {end - time.monotonic():.2f} giây", True)
                    try:
                        cb = mh.chuan_bi_bam(True)
                        if cb.get("gia_o") != gia:
                            mh.dien_gia(c["gia"])
                            cb = mh.chuan_bi_bam(False)
                    except Exception:
                        pass
            if not san and not loi_hop and cb and mh.tu_bam_co and so_mo < 6 and kip_lam_lai():
                so_mo += 1
                try:
                    san = mh.mo_hop_xac_nhan(c["gia"], cb, cho=max(0.08, min(0.3, fire - time.monotonic() - 0.05)))
                except HopThoaiLa as e:
                    ghi_log("Hộp xác nhận lúc chốt – không bấm Có", f"[bản {VERSION}] {e}", True)
                    loi_hop = True
                except Exception as e:
                    ghi_log("Lỗi mở hộp xác nhận", f"[bản {VERSION}] " + str(e).splitlines()[0][:160], True)
                if san and san[0] == "da_chao":
                    ghi_log("Chốt sớm", "trang không hỏi xác nhận nên giá đã gửi ngay khi mở hộp (vẫn trong 1 giây cuối)", True)
                    break
                if san and so_mo == 1:
                    ghi_log("Hộp xác nhận đã mở sẵn", san[2][:160])
            if fire - time.monotonic() <= 0.05:
                break
            self._cho_toi(min(fire - 0.045, time.monotonic() + 0.03))
        self._cho_toi(fire)
        lan, ket_qua, t_bam = 0, None, []
        cho_tl = 2 * mot_chieu + 0.25 + (c["dong_ho"].dao_dong() if c.get("dong_ho") else 0.0)    # chờ máy chủ trả lời
        t_co = -1.0                                # lần bấm "Có" gần nhất: hộp cần chút thời gian mới biến mất, đừng bấm chồng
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
                        t_co = time.monotonic()
                    elif lan == 0 and san and san[0] == "da_chao":
                        pass
                    else:
                        mh.bam_nhanh(cb)
                    t_bam.append(t)
                except Exception as e:
                    ghi_log("Lỗi bấm chốt", f"[bản {VERSION}] " + str(e).splitlines()[0][:160], True)
                    t_bam.append(time.monotonic())
                lan += 1
                han_cho = time.monotonic() + cho_tl
            try:
                if mh.da_chao_thanh_cong():
                    ket_qua = "ok"
                    break
                hop = mh.xac_nhan_neu_co(c["gia"]) if time.monotonic() - t_co > 0.12 else None   # hộp "Bạn có chắc chắn chào giá X?": đúng giá thì bấm đồng ý ngay
                if hop:
                    if hop[0] == "ok":
                        ket_qua = "ok"
                        break
                    if hop[0] == "da_xac_nhan":
                        t_co = time.monotonic()
                        ghi_log("Xác nhận chào giá", f"còn {end - t_co:.2f} giây, Tool Bid đã bấm đồng ý: " + hop[1])
                        han_cho = t_co + cho_tl          # chờ hệ thống trả lời, chưa bấm lại
                    elif not c.get("hop_" + hop[0] + hop[1]):
                        c["hop_" + hop[0] + hop[1]] = True
                        ghi_log("Hộp thoại lúc chốt" + (" – chưa bấm" if hop[0] == "la" else ""), f"[bản {VERSION}] {hop[1]}", True)
                        if hop[0] == "la":
                            lan = 99                  # không bấm Chào giá thêm khi có hộp lạ
                        elif hop[0] == "da_dong" and "Enter" not in hop[1]:
                            ket_qua = "tu_choi"       # hệ thống từ chối giá này: đừng gửi lại y nguyên, tính giá mới ở dưới
                            break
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
        elif ket_qua == "tu_choi":
            ghi_log("Giá chốt bị từ chối", chi_tiet, True)
        else:
            ghi_log("Chốt chưa được xác nhận", f"{chi_tiet}; không thấy thông báo thành công – xem lại Lịch sử chào giá", True)
            canh_bao("CHỐT GIÂY CUỐI CHƯA ĐƯỢC XÁC NHẬN – kiểm tra ngay")
        if ket_qua:
            self._giu_giay_cuoi(end, mot_chieu, c["gia"] if ket_qua == "ok" else None)

    def _giu_giay_cuoi(self, end, mot_chieu, vua):
        """Chốt xong mà còn kịp: đối thủ vượt lại thì chào tiếp theo bước, tới khi gửi nữa cũng không kịp giờ đóng."""
        c, mh = self.chot, self.page_mh
        v = lambda n: f"{n:,}".replace(",", ".")
        while time.monotonic() < end - mot_chieu - 0.15:
            try:
                snap = mh.chup()
                if snap.thu_hang == 1 or vua and (snap.gia_cua_toi is None or snap.gia_cua_toi > vua):
                    time.sleep(0.01)               # đang thấp nhất, hoặc trang chưa kịp hiện giá vừa chào
                    continue
                gia = _E().gia_theo_buoc(snap, self.rules, c["so_buoc"])
                if not gia:
                    ghi_log("Bị vượt sau khi chốt", f"giá thấp nhất {v(snap.gia_thap_nhat)} đ, thấp hơn 1 bước là dưới giá sàn", True)
                    return
                self._chac_dung_goi()
                ghi_log("Bị vượt sau khi chốt", f"giá thấp nhất {v(snap.gia_thap_nhat)} đ, chào tiếp {v(gia)} đ, còn {end - time.monotonic():.2f} giây")
                with LOCK:
                    STATE["n_bid"] += 1
                mh.chao_gia(gia)
                vua = gia
                ghi_log(f"Chào {v(gia)} đ", "thành công ở giây cuối")
            except HopThoaiLa as e:
                ghi_log("Hộp thoại lạ – chưa bấm", f"[bản {VERSION}] {e}", True)
                return
            except Exception as e:             # vd bị từ chối vì đối thủ vừa hạ thêm: còn giờ thì đọc lại và chào giá mới
                ghi_log("Lỗi chào lại ở giây cuối", f"[bản {VERSION}] " + str(e).splitlines()[0][:160], True)

    def run(self):
        nghi = 1.0
        while True:
            try:
                cmd, arg = self.q.get(timeout=nghi)
                if cmd == "mo":
                    self._mo()
                elif cmd == "dong":
                    self._huy_viec("Đã dừng vì cửa sổ muasamcong đóng.")
                    self.dong_tay = True
                    self._dong(het=bool(arg))
                    self.dang_dong = False
                elif cmd == "bat_dau" and not self.rules:
                    self._huy_viec("Đã dừng để bật bot.")
                    self._bat_dau(arg)
                elif cmd == "chon_goi":
                    self.goi_chon = arg
                elif cmd in ("mo_goi", "tim_goi"):
                    self._lam_viec(cmd[:-4], arg)
                elif cmd == "huy_viec":
                    self._huy_viec("Đã dừng.")
                elif cmd == "tai_lai" and self.rules and not self.ph:
                    if self._con_uoc() > CAM_TAI_LAI:
                        self._bat_phuc_hoi("bạn bấm Tải lại trang")
                    else:
                        ghi_log("Không tải lại", f"còn dưới {CAM_TAI_LAI} giây, tải lại có thể lỡ lượt chào", True)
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
                if self.ctx is None and NG.khoa_mo:
                    NG.danh_dau_mo(())
                if self.ctx is None and STATE["browser"] == "mo":
                    NG.khoa_chrome.nha()
                    cap_nhat(browser="dong", detected=None, cac_goi=[], canh_bao_trung="")
                if self.ctx and len(self.lan_tai) >= 10:
                    self._chan_lap()
                if self.rules:
                    nghi = self._mot_nhip()
                else:
                    nghi = 1.0
                    nhuong = bool(self.ctx) and bool(NG.goi_phien_khac_dang_chay()) and NG.chrome_con_nguoi_dung()
                    if nhuong and self.viec and time.monotonic() - getattr(self, "_luc_doc_tab", 0) < 3:
                        nghi = self._buoc_viec()       # đang tự mở gói: chỉ động tới tab của mình
                    elif self.ctx:
                        self._luc_doc_tab = time.monotonic()
                        if nhuong:
                            nghi = 3.0                 # bot khác đang chạy trong cùng cửa sổ: đọc thưa, nhường máy cho nó
                        self._dong_y_giam_gia()
                        mh, snap = self._tim_tab_chao_gia()
                        info = self._thong_tin_goi(mh, snap) if mh else None
                        cap_nhat(detected=info)
                        if self.tab_cho and (not self.tab_cho[1] or self.tab_cho[1].is_closed()):
                            self.tab_cho = None
                        NG.danh_dau_mo([*STATE["cac_goi"], self.ma_dang_mo, self.tab_cho[0] if self.tab_cho else ""])
                        if mh:
                            self._ghi_nhan_da_chao(info["ma"], snap)
                        else:
                            cap_nhat(canh_bao_trung="")
                        if mh:
                            self._nho_goi(info["ma"], mh.page.url)
                            cap_nhat(hsdt=None)
                        elif time.monotonic() - getattr(self, "_luc_doc_hsdt", 0) > 3:
                            self._luc_doc_hsdt = time.monotonic()
                            cap_nhat(hsdt=self._doc_hsdt())
                        if time.monotonic() - getattr(self, "_luc_luu_phien", 0) > 5 and NG.la_phien_dau():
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
CONG_TOI = 0
LUC_HOI = 0.0        # lần gần nhất giao diện hỏi trạng thái


def _ui_dong(da_hoi):
    """Người dùng đóng cửa sổ Tool Bid: tắt hết (mọi gói, tiến trình ngầm, cửa sổ Chrome do Tool Bid mở).
    Tải lại giao diện, chuyển sang gói khác hay còn cửa sổ Tool Bid khác đang mở thì không tắt.
    da_hoi: trình duyệt đã hỏi lại người dùng. Bot đang chạy mà chưa hỏi được thì mở lại giao diện, không lặng lẽ tắt bot."""
    if os.environ.get("TOOLBID_NO_UI") == "1" and os.environ.get("TOOLBID_DONG_LA_TAT") != "1":
        return
    luc = time.monotonic()
    time.sleep(3)
    try:
        ds = [x for x in NG.tong_hop(moi=True)["phien"] if x["song"]]
    except Exception:
        ds = []
    if LUC_HOI > luc + 0.3 or any(x.get("hoi_truoc", 99) < 2.5 for x in ds if x["id"] != PHIEN):
        return
    if not da_hoi and (STATE["running"] or any(x.get("running") for x in ds)):
        mo_giao_dien(f"http://127.0.0.1:{CONG_TOI}/#run")
        return
    _thoat_het()


def _thoat_het(mot=False, het=True):
    """Tắt Tool Bid. mot: chỉ phiên này."""
    if not mot:
        for x in NG.tong_hop(moi=True)["phien"]:
            if x["song"] and x["id"] != PHIEN:
                try:
                    NG.lenh(x, "quit", {"mot": True, "het": True})
                except Exception:
                    pass
    time.sleep(0.4)
    WORKER.dang_dong = True
    WORKER.q.put(("dong", het))
    han = time.monotonic() + 8                 # luồng trình duyệt có thể đang chờ một trang tải: đợi nó đóng Chrome cho xong
    while WORKER.dang_dong and time.monotonic() < han:
        time.sleep(0.1)
    if WORKER.dang_dong and het and WORKER.chrome:
        try:
            WORKER.chrome.terminate()          # đóng qua Chrome không được: tắt đúng tiến trình Chrome do Tool Bid mở
        except Exception:
            pass
    giu_may_thuc(False)
    os._exit(0)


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
                globals()["LUC_HOI"] = time.monotonic()
                nap_cai_dat()
                with LOCK:
                    s = json.loads(json.dumps(STATE))
                s["phien_so"], s["tai_khoan"] = PHIEN, NG.ten_tk()
                s["settings"] = {k: v for k, v in SETTINGS.items() if k != "telegram"}
                s["settings"]["telegram_ok"] = bool((SETTINGS.get("telegram") or {}).get("chat_id"))
                s["license"] = ban_quyen()
                s["demo"] = DEMO
                if s.get("phan_tich"):
                    s["phan_tich"] = dict(s["phan_tich"], hang_muc=s["phan_tich"]["hang_muc"][:50])
                return self._json(s)
            if self.path == "/api/history":
                return self._json(doc_json("lich_su.json", [])[:100])
            if self.path == "/api/goi_luu":
                return self._json(NG.goi_luu())
            if self.path == "/api/tom_tat":
                return self._json(tom_tat())
            if self.path == "/api/cac_phien":
                return self._json(NG.tong_hop())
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
            if DEMO and URL_MSC.startswith("file:"):
                return self._json({"ok": False, "message": "Bản chạy thử dùng trang giả lập, không tìm được gói trên muasamcong."})
            if STATE["running"]:
                return self._json({"ok": False, "message": "Bot của gói này đang chạy. Muốn mở thêm gói khác, bấm “+ Thêm gói” ở thanh trên cùng và nhập mã TBMT."})
            if p == "/api/goi/mo":
                ma = mo_goi.chuan_ma(b.get("ma"))
                if not ma:
                    return self._json({"ok": False, "message": "Mã TBMT không đúng dạng (ví dụ IB2600633120)."})
                try:
                    NG.duoc_mo(ma)
                except BiChan as e:
                    return self._json({"ok": False, "message": str(e)})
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
            if ok:
                nhan.nap_engine(force=True)   # có giấy phép mới → nạp lại lõi engine
            return self._json({"ok": ok, "message": msg, "license": ban_quyen()})
        elif p == "/api/license/refresh":
            LIC.refresh()
            return self._json({"ok": True, "license": ban_quyen()})
        elif p == "/api/tai_lai":
            WORKER.q.put(("tai_lai", None))
        elif p == "/api/stop":
            WORKER.q.put(("dung", None))
        elif p.startswith("/api/phien/"):
            try:
                return self._json(lenh_phien(p.rsplit("/", 1)[1], b))
            except BiChan as e:
                return self._json({"ok": False, "message": str(e)})
        elif p == "/api/goi_luu":
            if not (re.fullmatch(r"[A-Z0-9-]{1,40}", str(b.get("ma"))) and isinstance(b.get("g"), dict) and len(json.dumps(b)) < 2000):
                return self._json({"loi": "sai dữ liệu"}, 400)
            try:
                NG.luu_goi(b["ma"], b["g"])
            except BiChan as e:
                return self._json({"loi": str(e)}, 503)
        elif p == "/api/chon_goi":
            WORKER.q.put(("chon_goi", chuan_ma(b.get("ma"))))
        elif p == "/api/mode":
            cap_nhat(mode="de_xuat" if b.get("mode") == "de_xuat" else "tu_dong")
        elif p == "/api/settings":
            nap_cai_dat()
            for k in ("ma_ban_quyen", "ten_cong_ty", "setup_done", "bat_buoc_phan_tich", "tu_dong_y_giam_gia", "tu_bam_co", "tu_tai_lai"):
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
        elif p == "/api/ui_dong":
            threading.Thread(target=_ui_dong, args=(bool(b.get("da_hoi")),), daemon=True).start()
        elif p == "/api/quit":
            mot = bool(b.get("mot"))
            threading.Thread(target=_thoat_het, args=(mot, not mot or bool(b.get("het"))), daemon=True).start()
        elif p == "/api/open_logs":
            if os.name == "nt":
                os.startfile(str(DATA / "nhat_ky"))  # noqa
        else:
            return self._json({"loi": "không có"}, 404)
        return self._json({"ok": True})


# ---------------- nhiều gói, nhiều tài khoản ----------------
def tom_tat():
    """Tình trạng ngắn của phiên này cho thanh theo dõi chung."""
    with LOCK:
        d, chay = STATE["detected"] or {}, STATE["running"]
        return {"phien": PHIEN, "goc": str(NG.goc), "version": VERSION, "tk": NG.tk, "running": chay, "mode": STATE["mode"],
                "browser": STATE["browser"], "dot": STATE["dot"], "act": STATE["act"] if chay or STATE["result"] else "",
                "ma": (STATE.get("phien") or {}).get("ma") if chay else d.get("ma", ""), "tieu_de": d.get("tieu_de", ""),
                "hang": d.get("hang"), "gia_cua_toi": d.get("gia_cua_toi"), "con_lai": d.get("con_lai"), "luc": d.get("luc"),
                "xong": bool(STATE["result"]) and not chay, "hoi_truoc": round(time.monotonic() - LUC_HOI, 1)}


def lenh_phien(viec, b):
    if viec == "them":
        ma = mo_goi.chuan_ma(b.get("ma"))
        if str(b.get("ma") or "").strip() and not ma:
            raise BiChan("Mã TBMT không đúng dạng (ví dụ IB2600633120).")
        if ma:                                 # bị chặn thì báo ngay, không tạo phiên thừa
            NG.duoc_mo(ma, str(b.get("tk") or ""))
        p = NG.them(str(b.get("tk") or ""), b.get("ten"), CONG_GOC)
        try:
            t = NG.mo_phien(p)
        except BiChan:
            NG.bo(p["id"])
            raise
        NG.tong_hop(moi=True)
        kq = {"ok": True, "phien": t}
        if ma:
            try:
                r = NG.lenh(t, "goi/mo", {"ma": ma})
            except Exception:
                r = {"ok": False, "message": "Đã thêm gói nhưng chưa ra lệnh mở được: bấm Tự mở gói lại."}
            kq["mo_goi"] = r
        return kq
    if viec == "doi_ten":
        NG.doi_ten(str(b.get("tk") or ""), b.get("ten"))
        NG.tong_hop(moi=True)
        return {"ok": True}
    ds = NG.tong_hop(moi=True)["phien"]
    if viec == "dung_het":
        loi = []
        for x in ds:
            if x["song"] and x["running"]:
                try:
                    NG.lenh(x, "stop")
                except Exception:
                    loi.append(x["ma"] or x["ten_tk"])
        if loi:
            raise BiChan("KHÔNG dừng được bot của: " + ", ".join(loi) + ". Vào từng gói bấm Dừng khẩn cấp.")
        return {"ok": True}
    p = next((x for x in ds if x["id"] == b.get("id")), None)
    if not p:
        raise BiChan("Không còn phiên này.")
    if viec == "mo":
        return {"ok": True, "phien": NG.mo_phien(p)}
    if viec == "bo":
        if p["id"] == 0:
            raise BiChan("Đây là phiên chính, không bỏ được.")
        if p["song"] and p["running"]:
            raise BiChan("Bot của gói này đang chạy: dừng bot trước rồi mới đóng.")
        if p["song"]:
            NG.lenh(p, "quit", {"mot": True})
        NG.bo(p["id"])
        NG.tong_hop(moi=True)
        return {"ok": True}
    raise BiChan("Không có lệnh này.")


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
    try:                                   # bản cũ có thể đang chạy bot ở gói mở thêm
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/cac_phien", timeout=5) as r:
            if any(x.get("running") for x in json.loads(r.read())["phien"]):
                return True
    except Exception:
        pass                               # bản trước 1.5.0 chưa có nhiều gói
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


def _dam_bao_engine():
    """Nếu đã có giấy phép nhưng chưa nạp được engine (token cũ chưa có khóa),
    hỏi lại máy chủ một lần để lấy token mới (có khóa) rồi nạp engine."""
    try:
        if nhan.nap_engine():
            return
        if LIC.payload():       # có giấy phép hợp lệ trên máy
            LIC.refresh()       # lấy token mới kèm khóa giải mã engine
            nhan.nap_engine(force=True)
    except Exception:
        pass


def main():
    for o in (sys.stdout, sys.stderr):     # Windows: đầu ra có thể là bảng mã cp1252, in tiếng Việt sẽ làm chương trình dừng
        if o is not None and hasattr(o, "reconfigure"):
            o.reconfigure(errors="backslashreplace")
    pref = int(os.environ.get("TOOLBID_PORT", 8765))
    if PHIEN == 0 and dang_chay_san(pref):
        mo_giao_dien(f"http://127.0.0.1:{pref}/")
        return
    port = cong_trong(pref)
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    NG.ghi_danh(port)
    globals()["CONG_TOI"] = port
    WORKER.start()
    if not DEMO and PHIEN == 0:
        threading.Thread(target=_dam_bao_engine, daemon=True).start()
        LIC.start_background(lambda: any(x.get("running") for x in NG.tong_hop()["phien"]))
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
