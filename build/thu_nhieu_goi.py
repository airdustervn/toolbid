"""Thử nhiều gói, nhiều tài khoản cùng lúc trên TRANG GIẢ LẬP (không vào muasamcong thật).

  python build/thu_nhieu_goi.py [đường dẫn ToolBid.exe]      (không có tham số: chạy app/toolbid_app.py)

Ba gói đóng cùng một lúc: gói A, B do tài khoản 1 (chung cửa sổ, hai tab), gói C do tài khoản 2 (cửa sổ riêng).
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

GOC = Path(__file__).resolve().parent.parent
MOCK = (GOC / "app" / "mock_muasamcong.html").as_uri()
DATA = Path(tempfile.mkdtemp(prefix="toolbid-nhieu-goi-"))
CONG = 8775
A, B, C, D = "IB2600000001", "IB2600000002", "IB2600000003", "IB2600000004"
MO = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def goi(cong, duong, body=None, cho=60):
    r = urllib.request.Request(f"http://127.0.0.1:{cong}/api/{duong}", None if body is None else json.dumps(body).encode(),
                               {"Content-Type": "application/json"})
    with MO.open(r, timeout=cho) as x:
        return json.loads(x.read())


def cho(ten, ham, giay=30):
    han = time.time() + giay
    while time.time() < han:
        try:
            v = ham()
            if v:
                return v
        except (OSError, TypeError):
            pass
        time.sleep(0.2)
    for k in (CONG, 8901, 8902):               # để biết bot đang kẹt ở đâu
        s = song(k)
        if s:
            print(k, {x: s[x] for x in ("running", "act", "why", "error")}, s["log"][:4], flush=True)
    raise SystemExit(f"LỖI: chờ quá lâu: {ten}")


def dung(ten, dk, them=""):
    print(("ĐÚNG  " if dk else "SAI   ") + ten, them if not dk else "", flush=True)
    if not dk:
        dung.sai += 1


dung.sai = 0
st = lambda cong: goi(cong, "state")
sat_san = lambda san: -(-san // 500_000) * 500_000      # trang giả lập: giá trần 260 triệu, bước 500 nghìn
trang = lambda ma, **kw: MOCK + "?" + "&".join(f"{k}={v}" for k, v in dict(ma=ma, dur=900, **kw).items())
luat = lambda ma, san, **kw: dict({"ma": ma, "gia_san": san, "kieu": "chot", "che_do": "tu_dong", "truoc_gio_dong_giay": 0.5}, **kw)


def main():
    lenh = [sys.argv[1]] if len(sys.argv) > 1 else [sys.executable, str(GOC / "app" / "toolbid_app.py")]
    env = dict(os.environ, TOOLBID_DEMO="1", TOOLBID_NO_UI="1", TOOLBID_PORT=str(CONG), TOOLBID_DATA=str(DATA),
               TOOLBID_URL=MOCK + "?dur=900")
    subprocess.Popen(lenh, env=env)
    cho("Tool Bid mở", lambda: st(CONG), 60)
    with sync_playwright() as p:
        try:
            chay(p)
        finally:
            goi(CONG, "quit", {})
    cho("mọi phiên đóng", lambda: not any(song(c) for c in (CONG, 8901, 8902)), 25)
    dung("Thoát đóng hết mọi phiên", True)
    sys.exit(1 if dung.sai else 0)


def song(cong):
    try:
        return st(cong)
    except OSError:
        return None


def chay(p):
    goi(CONG, "browser/open", {})
    cho("cửa sổ tài khoản 1", lambda: st(CONG)["detected"])
    c1 = p.chromium.connect_over_cdp("http://127.0.0.1:" + (DATA / "cdp_port.txt").read_text()).contexts[0]
    ta = next(x for x in c1.pages if "ma=" in x.url)
    ta.goto(trang(A))
    cho("nhận gói A", lambda: st(CONG)["detected"]["ma"] == A)

    r1 = goi(CONG, "phien/them", {"tk": "chinh"})["phien"]            # thêm gói, cùng tài khoản 1
    r2 = goi(CONG, "phien/them", {"ten": "Công ty B"})["phien"]       # tài khoản mới
    k1, k2 = r1["cong"], r2["cong"]
    dung("Từ chối tài khoản trùng tên", not goi(CONG, "phien/them", {"ten": "công ty b"})["ok"])
    goi(k2, "browser/open", {})
    cho("cửa sổ tài khoản 2", lambda: st(k2)["detected"])
    c2 = p.chromium.connect_over_cdp("http://127.0.0.1:" + (DATA / "tai_khoan" / "tk2" / "cdp_port.txt").read_text()).contexts[0]
    dung("Hai tài khoản có hai cửa sổ Chrome tách biệt", len(c1.pages) == 1 and len(c2.pages) == 1)
    tc = c2.pages[0]
    tb = c1.new_page()

    # --- chặn hai tài khoản cùng một gói ---
    tc.goto(trang(A))
    cho("tài khoản 2 mở gói A", lambda: st(k2)["detected"]["ma"] == A)
    dung("Cảnh báo hai tài khoản mở cùng gói", all(x["trung"] for x in goi(CONG, "cac_phien")["phien"] if x.get("ma") == A)
         or cho("trung", lambda: any(x["trung"] for x in goi(CONG, "cac_phien")["phien"]), 5))
    goi(CONG, "start", luat(A, 250_000_000, che_do="de_xuat"))
    cho("bot A chạy", lambda: st(CONG)["running"])
    goi(k2, "start", luat(A, 240_000_000))
    cho("báo lỗi trùng gói", lambda: "Hai tài khoản" in st(k2)["error"], 5)
    dung("Tài khoản 2 không bật được bot cho gói tài khoản 1 đang chạy", not st(k2)["running"])
    goi(CONG, "stop", {})
    cho("bot A dừng", lambda: not st(CONG)["running"])
    goi(k2, "start", luat(A, 240_000_000, che_do="de_xuat"))
    cho("bot tk2", lambda: st(k2)["running"], 5)
    dung("Gói chưa có giá chào nào thì được trả lại khi dừng bot", True)
    goi(k2, "stop", {})
    cho("dừng", lambda: not st(k2)["running"])
    tc.goto(trang(C))

    # --- ba gói đóng cùng lúc, mỗi gói một giá sàn; đối thủ bắn ở giây cuối ---
    dong = int(time.time() + 34)
    dong = (dong - (dong % 60 == 59)) * 1000                          # tròn giây như phiên thật; Tool Bid coi giây 59 là tròn phút
    san = {A: 249_300_000, B: 238_700_000, C: 227_100_000}
    kw = dict(dong=dong, tre=60, ban_cuoi=1.2, san_b=250_000_000)
    ta.goto(trang(A, **kw)); tb.goto(trang(B, **kw)); tc.goto(trang(C, **kw))
    cho("phiên 0 thấy hai gói", lambda: set(st(CONG)["cac_goi"]) == {A, B})
    goi(CONG, "chon_goi", {"ma": A}); goi(k1, "browser/open", {}); goi(k1, "chon_goi", {"ma": B})
    cho("nhận đúng gói", lambda: st(CONG)["detected"]["ma"] == A and st(k1)["detected"]["ma"] == B and st(k2)["detected"]["ma"] == C)
    goi(CONG, "start", luat(B, san[B]))
    cho("chặn nhầm gói", lambda: "Giá sàn vừa nhập" in st(CONG)["error"], 5)
    dung("Giá sàn của gói này không dùng được cho gói khác", not st(CONG)["running"])
    for k, m in ((CONG, A), (k1, B), (k2, C)):
        goi(k, "start", luat(m, san[m]))
    cho("ba bot chạy", lambda: all(st(k)["running"] for k in (CONG, k1, k2)), 6)
    dung("Đang chạy 3 bot cùng lúc", sum(bool(x.get("running")) for x in goi(CONG, "cac_phien")["phien"]) == 3
         or cho("3", lambda: sum(bool(x.get("running")) for x in goi(CONG, "cac_phien")["phien"]) == 3, 4))
    cho("ba phiên xong", lambda: not any(st(k)["running"] for k in (CONG, k1, k2)), 50)
    for t, m in ((ta, A), (tb, B), (tc, C)):
        kq = t.evaluate("__ketQua()")
        toi = next((x for x in kq if x["ai"] == "Tôi"), {})
        dung(f"Gói {m}: chào sát giá sàn của gói đó, đúng bước, đúng giờ", toi.get("gia") == sat_san(san[m]) and 0 < toi["con_lai"] < 1, kq)
        print("       ", toi, flush=True)
    ls = goi(k1, "history")
    dung("Lịch sử chung có đủ 3 phiên kèm tài khoản", {(x["ma"], x["tai_khoan"]) for x in ls[:3]} ==
         {(A, "Tài khoản 1"), (B, "Tài khoản 1"), (C, "Công ty B")}, ls[:3])

    # --- sau khi đã chào: tài khoản kia không vào được, kể cả khi bot đã dừng ---
    tc.goto(trang(A))
    cho("tk2 mở A", lambda: st(k2)["detected"]["ma"] == A)
    goi(k2, "start", luat(A, 240_000_000))
    cho("chặn", lambda: "đã do Tài khoản 1 chào" in st(k2)["error"], 5)
    dung("Gói tài khoản 1 đã chào: tài khoản 2 bị chặn dù bot kia đã dừng", not st(k2)["running"])

    # --- đổi gói giữa chừng: bot không được chào nhầm sang gói mới ---
    tc.goto(trang(D))
    cho("tk2 mở D", lambda: st(k2)["detected"]["ma"] == D)
    goi(k2, "start", luat(D, 230_000_000, kieu="phan_ung", chot_cuoi_giay=0))
    cho("bot D chào", lambda: st(k2)["running"] and st(k2)["n_bid"] >= 1, 10)      # n_bid của phiên trước còn hiện tới khi bot mới bật
    tc.goto(trang(A, nhip=1))
    cho("tạm ngưng", lambda: "tạm ngưng" in st(k2)["act"], 15)      # lần chào đang dở có thể mất vài giây mới bỏ cuộc
    time.sleep(3)
    dung("Đổi tab sang gói khác giữa phiên: bot ngưng, không chào vào gói mới",
         not any(x["ai"] == "Tôi" for x in tc.evaluate("__ketQua()")) and st(k2)["running"])
    n = st(k2)["n_bid"]
    tc.goto(trang(D, nhip=1))
    cho("chạy tiếp", lambda: st(k2)["n_bid"] > n, 10)
    dung("Mở lại đúng gói thì bot chạy tiếp", True)
    dung("Không đóng được gói đang chạy bot", not goi(CONG, "phien/bo", {"id": r2["id"]})["ok"])
    goi(CONG, "phien/dung_het", {})
    cho("dừng hết", lambda: not st(k2)["running"], 5)
    dung("Dừng tất cả bot", True)
    dung("Đóng một gói", goi(CONG, "phien/bo", {"id": r1["id"]})["ok"])
    cho("phiên 1 đóng", lambda: not song(k1), 10)
    dung("Cửa sổ tài khoản 1 vẫn mở cho gói còn lại", st(CONG)["browser"] == "mo" and ta.evaluate("1") == 1)


if __name__ == "__main__":
    main()
