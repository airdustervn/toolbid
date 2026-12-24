"""Thử tự mở gói theo mã khi chạy nhiều gói, nhiều tài khoản cùng lúc – trên trang mẫu, KHÔNG vào muasamcong thật.

  python build/thu_mo_nhieu_goi.py [đường dẫn ToolBid.exe]      (không có tham số: chạy app/toolbid_app.py)

Trang tìm kiếm và thông báo mời thầu lấy từ thu_mo_goi.py; màn hình chào giá là app/mock_muasamcong.html.
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

import thu_mo_goi as mau

GOC = Path(__file__).resolve().parent.parent
DATA = Path(tempfile.mkdtemp(prefix="toolbid-mo-nhieu-"))
CONG = 8775
A, B, C, D, E = "IB2600633120", "IB2600000002", "IB2600000100", "IB2600000101", "IB2600000102"
CHUA_KY = "IB2600000004"
SAN = {A: 249_300_000, B: 238_700_000, C: 227_100_000}
MO = urllib.request.build_opener(urllib.request.ProxyHandler({}))
NHAT_KY, BOM = [], []         # các yêu cầu trang mẫu nhận được; tab để bài thử xử lý sự kiện Playwright trong lúc chờ
LAN_MO, DONG = [], {}          # các lượt tải màn hình chào giá; giờ đóng từng gói (ms)


class Trang(mau.Trang):
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        NHAT_KY.append((round(time.time() % 1000, 1), self.path[:70]))
        if "/bidonlinefe/" not in u.path:
            return super().do_GET()
        g = next(g for g in mau.GOI if g["id"] == u.path.split("/")[-1])
        if g.get("chua_ky"):
            return super().do_GET()
        ma = g["notifyNo"]
        if "ma=" not in u.query:
            q = urllib.parse.urlencode(dict(ma=ma, dong=DONG.get(ma, int((time.time() + 900) * 1000)), tre=60, ban_cuoi=1.2, san_b=250_000_000))
            return self._gui("", ma=302, them=[("Location", u.path + "?" + q)])
        LAN_MO.append(ma)
        self._gui((GOC / "app" / "mock_muasamcong.html").read_text(encoding="utf-8"))


def goi(cong, duong, body=None):
    r = urllib.request.Request(f"http://127.0.0.1:{cong}/api/{duong}", None if body is None else json.dumps(body).encode(),
                               {"Content-Type": "application/json"})
    with MO.open(r, timeout=60) as x:
        return json.loads(x.read())


st = lambda cong: goi(cong, "state")
ma_o = lambda cong: (st(cong)["detected"] or {}).get("ma")
viec = lambda cong: st(cong)["viec"] or {}


def cac_tab(ctx):
    ctx.pages[0].wait_for_timeout(300)       # Playwright chỉ cập nhật danh sách tab khi đang xử lý sự kiện
    return {p.url.split("ma=")[1].split("&")[0]: p for p in ctx.pages if "/bidonlinefe/" in p.url and "ma=" in p.url}


cac_ma = lambda ctx: sorted(cac_tab(ctx))


def nghi(giay):
    """Chờ mà vẫn xử lý sự kiện Playwright. Bài thử cũng là một chương trình gắn vào Chrome của Tool Bid; nếu nó đứng im thì
    trên Windows, tab mới do Tool Bid mở trong Chrome đó cũng đứng im theo (tải trang hết giờ)."""
    BOM[0].wait_for_timeout(giay * 1000) if BOM else time.sleep(giay)


def gio_dong(sau):
    """Giờ đóng (ms) tròn giây như phiên thật; tránh giây 59 vì Tool Bid coi giờ sát phút là tròn phút."""
    t = int(time.time() + sau)
    return (t - (t % 60 == 59)) * 1000


def cho(ten, ham, giay=30):
    han = time.time() + giay
    while time.time() < han:
        try:
            v = ham()
            if v:
                return v
        except (OSError, TypeError):
            pass
        nghi(0.2)
    print("lúc", round(time.time() % 1000, 1), "yêu cầu cuối:", NHAT_KY[-12:], flush=True)
    for f in DATA.rglob("cdp_port.txt"):
        with MO.open(f"http://127.0.0.1:{f.read_text()}/json", timeout=10) as r:
            print(f.parent.name, [(t["type"], t["url"][:90]) for t in json.loads(r.read())], flush=True)
    for k in (CONG, 8901, 8902):
        try:
            s = st(k)
            print(k, {x: s[x] for x in ("running", "act", "why", "error", "viec", "cac_goi", "detected")}, flush=True)
        except OSError:
            pass
    raise SystemExit(f"LỖI: chờ quá lâu: {ten}")


def dung(ten, dk, them=""):
    print(("ĐÚNG  " if dk else "SAI   ") + ten, them if not dk else "", flush=True)
    dung.sai += not dk


dung.sai = 0


def main():
    mau.TT["dang_nhap"] = True
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Trang)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    lenh = [sys.argv[1]] if len(sys.argv) > 1 else [sys.executable, str(GOC / "app" / "toolbid_app.py")]
    subprocess.Popen(lenh, env=dict(os.environ, TOOLBID_DEMO="1", TOOLBID_NO_UI="1", TOOLBID_PORT=str(CONG), TOOLBID_DATA=str(DATA),
                                    TOOLBID_URL=f"http://127.0.0.1:{srv.server_port}"))
    cho("Tool Bid mở", lambda: st(CONG), 60)
    with sync_playwright() as p:
        try:
            chay(p)
        finally:
            goi(CONG, "quit", {})
            time.sleep(3)
    sys.exit(1 if dung.sai else 0)


def chay(p):
    cua_so = lambda *d: p.chromium.connect_over_cdp("http://127.0.0.1:" + DATA.joinpath(*d, "cdp_port.txt").read_text()).contexts[0]
    dong = gio_dong(48)
    DONG.update({m: dong for m in SAN})
    luat = lambda ma: {"ma": ma, "gia_san": SAN[ma], "kieu": "chot", "che_do": "tu_dong", "truoc_gio_dong_giay": 0.5}

    # --- tài khoản 1 tự mở gói A rồi bật bot ---
    goi(CONG, "goi/mo", {"ma": A})
    cho("mở A", lambda: ma_o(CONG) == A)
    c1 = cua_so()
    BOM.append(c1.pages[0])
    ta = cac_tab(c1)[A]
    ta.evaluate("window.__dau = 1")
    r = goi(CONG, "phien/them", {"ten": "Công ty B", "ma": A})
    dung("Tài khoản khác bị chặn ngay từ bước mở gói, không tạo phiên thừa", not r["ok"] and "đang mở ở Tài khoản 1" in r["message"]
         and len(goi(CONG, "cac_phien")["phien"]) == 1, r)
    goi(CONG, "start", luat(A))
    cho("bot A chạy", lambda: st(CONG)["running"])
    dung("Phiên đang chạy bot không tự mở gói khác", "Thêm gói" in goi(CONG, "goi/mo", {"ma": B}).get("message", ""))

    # --- bot A đang chạy: thêm gói B cùng tài khoản và gói C tài khoản mới, mỗi gói tự mở theo mã ---
    k1 = goi(CONG, "phien/them", {"tk": "chinh", "ma": B})["phien"]["cong"]
    k2 = goi(CONG, "phien/them", {"ten": "Công ty B", "ma": C})["phien"]["cong"]
    cho("mở B và C", lambda: ma_o(k1) == B and ma_o(k2) == C and viec(k1)["trang_thai"] == viec(k2)["trang_thai"] == "xong")
    c2 = cua_so("tai_khoan", "tk2")
    dung("Mỗi gói mở đúng cửa sổ của tài khoản nó", (cac_ma(c1), cac_ma(c2)) == (sorted([A, B]), [C]), (cac_ma(c1), cac_ma(c2)))
    dung("Tab đang có bot chạy không bị tải lại hay chuyển trang", LAN_MO.count(A) == 1 and ta.evaluate("window.__dau") == 1 and st(CONG)["running"], LAN_MO)
    r = goi(k2, "goi/mo", {"ma": A})
    dung("Tài khoản 2 không mở được gói đang có bot của tài khoản 1", not r["ok"] and "Hai tài khoản" in r["message"], r)
    for k, m in ((k1, B), (k2, C)):
        goi(k, "start", luat(m))
    cho("ba bot chạy", lambda: all(st(k)["running"] for k in (CONG, k1, k2)), 8)
    cho("ba phiên xong", lambda: not any(st(k)["running"] for k in (CONG, k1, k2)), 50)
    for ctx, m in ((c1, A), (c1, B), (c2, C)):
        kq = cac_tab(ctx)[m].evaluate("__ketQua()")
        toi = next((x for x in kq if x["ai"] == "Tôi"), {})
        dung(f"Gói {m}: chào sát giá sàn của gói đó, đúng bước, đúng giờ", toi.get("gia") == -(-SAN[m] // 500_000) * 500_000 and 0 < toi["con_lai"] < 1, kq)
    r = goi(k2, "goi/mo", {"ma": B})
    dung("Gói tài khoản 1 đã chào: tài khoản 2 không mở được dù bot đã dừng", not r["ok"] and "đã do Tài khoản 1" in r["message"], r)

    # --- hai tài khoản bấm mở cùng một gói cùng lúc: chỉ một bên được ---
    with ThreadPoolExecutor(2) as ex:
        kq = list(ex.map(lambda k: goi(k, "goi/mo", {"ma": D}), (k1, k2)))
    ket = lambda k: (viec(k).get("ma") == D and viec(k)["trang_thai"] in ("xong", "loi") and viec(k)["trang_thai"]) or None
    cho("một bên mở xong", lambda: "xong" in (ket(k1), ket(k2)))
    nghi(1)
    dung("Hai tài khoản bấm cùng lúc: đúng một bên mở được", sorted([ket(k1) or "loi", ket(k2) or "loi"]) == ["loi", "xong"]
         and LAN_MO.count(D) == 1 and len([1 for c in (c1, c2) if D in cac_ma(c)]) == 1, (kq, viec(k1), viec(k2), LAN_MO))

    # --- gói mở tay ở tài khoản 2 cũng chặn; đóng tab thì tài khoản 1 mở được ---
    goi(k2, "goi/mo", {"ma": E})
    cho("tk2 mở E", lambda: ma_o(k2) == E)
    dung("Gói đang mở ở tài khoản 2: tài khoản 1 không mở được", not goi(k1, "goi/mo", {"ma": E})["ok"])
    cac_tab(c2)[E].close()
    cho("được mở sau khi đóng tab", lambda: goi(k1, "goi/mo", {"ma": E})["ok"], 8)
    cho("tk1 mở E", lambda: ma_o(k1) == E)
    dung("Đóng tab ở tài khoản 2 thì tài khoản 1 mở được", True)
    goi(k2, "goi/mo", {"ma": CHUA_KY})
    cho("tk2 chờ ký", lambda: viec(k2)["ma"] == CHUA_KY and viec(k2)["trang_thai"] == "can_ban", 60)
    nghi(2)
    dung("Tài khoản 2 đang chờ ký đơn: tài khoản 1 cũng không mở được gói đó", not goi(k1, "goi/mo", {"ma": CHUA_KY})["ok"])
    d1, d2 = (json.loads((DATA / Path(*x) / "goi_da_mo.json").read_text(encoding="utf-8")) for x in ((), ("tai_khoan", "tk2")))
    dung("Địa chỉ gói đã mở lưu riêng từng tài khoản", {A, B} <= set(d1) and C in d2 and C not in d1 and A not in d2, (list(d1), list(d2)))


if __name__ == "__main__":
    main()
