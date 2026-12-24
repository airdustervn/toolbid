"""Đi trọn đường dùng thật qua GIAO DIỆN, như người dùng vừa cài máy – trên trang mẫu, KHÔNG vào muasamcong thật.

  python build/thu_duong_dung.py [đường dẫn ToolBid.exe]
  BAN_CU=thư_mục_mã_nguồn_bản_cũ  → thêm phần cài đè: nhập gói ở bản cũ rồi mở bản này, gói và giá sàn phải còn.
"""
import json
import os
import subprocess
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

import thu_mo_nhieu_goi as T

DATA, CONG = T.DATA, T.CONG
CU = "IB2600009999"
NGUON = [sys.argv[1]] if len(sys.argv) > 1 else [sys.executable, str(T.GOC / "app" / "toolbid_app.py")]
dung, cho, st = T.dung, T.cho, T.st
URL = f"http://127.0.0.1:{CONG}/"


def bat(lenh, **them):
    subprocess.Popen(lenh, env=dict(os.environ, TOOLBID_DEMO="1", TOOLBID_NO_UI="1", TOOLBID_PORT=str(CONG), TOOLBID_DATA=str(DATA), **them))
    cho("Tool Bid mở", lambda: st(CONG), 60)


def thoat():
    T.goi(CONG, "quit", {})

    def tat():
        try:
            st(CONG)
        except OSError:
            return True
    cho("Tool Bid thoát", tat, 15)


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), T.Trang)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    goc = f"http://127.0.0.1:{srv.server_port}"
    with sync_playwright() as p:
        loi = []

        def cua_so_ui(ho_so):
            c = p.chromium.launch_persistent_context(str(DATA / ho_so), channel="chrome", headless=True, viewport={"width": 1280, "height": 900})
            g = c.pages[0]
            g.on("pageerror", lambda e: loi.append(str(e)))
            g.goto(URL)
            g.wait_for_timeout(1500)
            return c, g
        try:
            if os.environ.get("BAN_CU"):
                cai_de(cua_so_ui, goc)
            else:
                bat(NGUON, TOOLBID_URL=goc)
            c, ui = cua_so_ui("ui-thu")
            chay(p, ui, goc)
            T.BOM.clear()
            c.close()
            # --- đóng, mở lại với giao diện sạch: gói và giá sàn lấy từ tệp ---
            thoat()
            bat(NGUON, TOOLBID_URL=goc)
            c, ui = cua_so_ui("ui-moi")
            dung("Mở lại Tool Bid: không hỏi cài đặt lần đầu nữa", ui.locator("#s-prep.on").count() == 1)
            mong = {T.A, T.B, T.C} | ({CU} if os.environ.get("BAN_CU") else set())
            co = {o.get_attribute("value") for o in ui.locator("#giamChon option").all()}
            dung("Mở lại Tool Bid: các gói đã nhập còn đủ", mong <= co, co)
            ui.fill("#moMa", T.B)
            ui.click("#moB")
            ui.wait_for_function("m => document.querySelector('#pkg').innerText.includes(m)", arg=T.B, timeout=30000)
            dung("Mở lại gói cũ: giá sàn đã lưu hiện sẵn", ui.input_value("#floor") == "238.700.000", ui.input_value("#floor"))
            dung("Mở lại gói cũ: nhớ kiểu chạy đã chọn cho gói đó", ui.locator("#wins .on").get_attribute("data-v") == "all")
            c.close()
        finally:
            try:
                thoat()
            except OSError:
                pass
        dung("Giao diện không báo lỗi", not loi, loi)
    sys.exit(1 if dung.sai else 0)


def cai_de(cua_so_ui, goc):
    bat([sys.executable, str(Path(os.environ["BAN_CU"]) / "app" / "toolbid_app.py")], TOOLBID_URL=goc)
    v = st(CONG)["version"]
    c, ui = cua_so_ui("ui-thu")
    ui.evaluate("fetch('/api/settings', {method: 'POST', body: JSON.stringify({setup_done: true})})")
    ui.reload()
    ui.wait_for_selector("#s-prep.on")
    ui.fill("#giamMaIn", CU)
    ui.fill("#giamSan", "1137000000")
    ui.fill("#giamGt", "2")
    ui.click("#giamLuu")
    ui.wait_for_timeout(500)
    c.close()
    # mở bản mới khi bản cũ còn chạy: bản mới tự tắt bản cũ
    subprocess.Popen(NGUON, env=dict(os.environ, TOOLBID_DEMO="1", TOOLBID_NO_UI="1", TOOLBID_PORT=str(CONG), TOOLBID_DATA=str(DATA), TOOLBID_URL=goc))
    cho("bản mới thay bản cũ", lambda: st(CONG)["version"] != v, 40)
    c, ui = cua_so_ui("ui-thu")
    ui.select_option("#giamChon", CU)
    ui.wait_for_timeout(300)
    dung(f"Cài đè từ {v}: gói và giá sàn còn nguyên", (ui.input_value("#giamSan"), ui.input_value("#giamGt")) == ("1.137.000.000", "2"),
         (ui.input_value("#giamSan"), ui.input_value("#giamGt")))
    cho("ghi vào tệp", lambda: json.loads((DATA / "goi_da_luu.json").read_text(encoding="utf-8"))[CU]["san"] == 1137000000, 5)
    dung("Gói của bản cũ được chuyển vào tệp trên máy", True)
    c.close()
    T.goi(CONG, "settings", {"setup_done": False})


def chay(p, ui, goc):
    pkg = lambda ma: ui.wait_for_function("m => document.querySelector('#pkg').innerText.includes(m)", arg=ma, timeout=40000)

    # --- lần đầu: cài đặt ba bước ---
    ui.wait_for_selector("#s-setup.on")
    ui.fill("#cty", "Công ty thử")
    ui.click("#go2")
    ui.wait_for_selector("#p2.on")
    ui.click("#go3")
    ui.click("#done")
    ui.wait_for_selector("#s-prep.on")
    dung("Cài đặt lần đầu xong thì vào Chuẩn bị phiên", True)

    # --- bước 6: nhập mã khi chưa mở cửa sổ, chưa đăng nhập ---
    T.DONG[T.A] = T.gio_dong(55)
    ui.fill("#moMa", T.A)
    ui.click("#moB")
    ui.wait_for_function("document.querySelector('#viecChu').innerText.includes('đăng nhập')", timeout=40000)
    dung("Chưa đăng nhập: Tool Bid tự mở muasamcong, tìm gói rồi nhờ đăng nhập", True)
    ctx = p.chromium.connect_over_cdp("http://127.0.0.1:" + (DATA / "cdp_port.txt").read_text()).contexts[0]
    T.BOM[:] = [ui]
    ctx.pages[-1].goto(goc + "/login?ve=/")
    T.mau.TT["dang_nhap"] = True
    pkg(T.A)
    dung("Đăng nhập xong: tự vào tab Chào giá", not st(CONG)["running"])

    def chao_cua_toi(ma):
        return [x["gia"] for x in T.cac_tab(ctx)[ma].evaluate("__ketQua()") if x["ai"] == "Tôi"]

    if os.environ.get("BAN_CU"):
        dung("Cài đè: giữ kiểu chạy đang chọn ở bản cũ", ui.locator("#wins .on").count() == 1)
    else:
        dung("Máy mới: chưa chọn kiểu chạy thì chưa bật được bot", ui.locator("#wins .on").count() == 0 and ui.locator("#startB").is_disabled())

    def bat_bot(san, kieu):
        ui.fill("#floor", san)
        ui.click(f"#wins [data-v={kieu}]")
        ui.wait_for_function("!document.querySelector('#startB').disabled")
        ui.click("#startB")
        ui.wait_for_timeout(300)
        if ui.locator("#sanOk").is_visible():
            ui.click("#sanOk")
        cho("bot chạy", lambda: st(CONG)["running"], 10)
        ui.wait_for_selector("#s-run.on")

    # --- Chốt giây cuối, có hộp Có/Không ---
    bat_bot("249300000", "chot")
    cho("chốt xong", lambda: not st(CONG)["running"], 60)
    dung("Chốt giây cuối: tự bấm Có, một lần, sát giá sàn và đúng bước", chao_cua_toi(T.A) == [249_500_000], chao_cua_toi(T.A))

    # --- Suốt phiên, rồi dừng khẩn cấp ---
    ui.evaluate("location.hash = '#prep'")
    ui.fill("#moMa", T.B)
    ui.click("#moB")
    pkg(T.B)
    dung("Gói mới lấy theo kiểu chạy chọn gần nhất", ui.locator("#wins .on").get_attribute("data-v") == "chot")
    dung("Sang gói mới: ô giá sàn trống", ui.input_value("#floor") == "", ui.input_value("#floor"))
    bat_bot("238700000", "all")
    cho("đã chào", lambda: st(CONG)["n_bid"] >= 1 and chao_cua_toi(T.B), 15)
    ui.click("#stopB")
    cho("dừng", lambda: not st(CONG)["running"], 5)
    n = len(chao_cua_toi(T.B))
    time.sleep(5)
    dung("Suốt phiên: có chào, bấm Dừng thì không chào thêm, không dưới giá sàn",
         len(chao_cua_toi(T.B)) == n and min(chao_cua_toi(T.B)) >= 238_700_000, chao_cua_toi(T.B))

    # --- X phút cuối: im lặng tới đúng lúc ---
    ui.evaluate("location.hash = '#prep'")
    T.DONG[T.C] = T.gio_dong(85)
    ui.fill("#moMa", T.C)
    ui.click("#moB")
    pkg(T.C)
    ui.evaluate("document.querySelector('#winMin').closest('details').open = true")
    ui.fill("#winMin", "1")
    bat_bot("227100000", "last")
    time.sleep(3)
    con = T.DONG[T.C] / 1000 - time.time()
    dung("X phút cuối: chưa tới giờ thì im lặng", con > 60 and not chao_cua_toi(T.C), (con, chao_cua_toi(T.C)))
    cho("tới giờ thì chào", lambda: chao_cua_toi(T.C), 40)
    dung("X phút cuối: tới giờ mới chào", T.DONG[T.C] / 1000 - time.time() < 60.5)
    ui.click("#stopB")
    cho("dừng", lambda: not st(CONG)["running"], 5)


if __name__ == "__main__":
    main()
