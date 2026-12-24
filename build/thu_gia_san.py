"""Thử giao diện: giá sàn đồng bộ giữa hai ô, tự lưu theo từng gói, không lẫn sang gói khác (trang giả lập).

  python build/thu_gia_san.py
"""
import os
import subprocess
import sys

from playwright.sync_api import sync_playwright

import thu_nhieu_goi as T

A, B, C = T.A, T.B, T.C


def main():
    subprocess.Popen([sys.executable, str(T.GOC / "app" / "toolbid_app.py")],
                     env=dict(os.environ, TOOLBID_DEMO="1", TOOLBID_NO_UI="1", TOOLBID_PORT=str(T.CONG), TOOLBID_DATA=str(T.DATA),
                              TOOLBID_URL=T.MOCK + "?dur=900"))
    T.cho("Tool Bid mở", lambda: T.st(T.CONG), 60)
    T.goi(T.CONG, "settings", {"setup_done": True})
    T.goi(T.CONG, "browser/open", {})
    T.cho("cửa sổ", lambda: T.st(T.CONG)["detected"])
    with sync_playwright() as p:
        try:
            chay(p)
        finally:
            T.goi(T.CONG, "quit", {})
    sys.exit(1 if T.dung.sai else 0)


def chay(p):
    c1 = p.chromium.connect_over_cdp("http://127.0.0.1:" + (T.DATA / "cdp_port.txt").read_text()).contexts[0]
    tab = next(x for x in c1.pages if "ma=" in x.url)
    b = p.chromium.launch(channel="chrome", headless=True)
    ctx = b.new_context(viewport={"width": 1280, "height": 900})
    ui = ctx.new_page()
    loi = []
    ui.on("pageerror", lambda e: loi.append(str(e)))

    def sang(ma, trang=None, t=None, **kw):
        (t or tab).goto(T.trang(ma, **kw))
        thay(ma, trang)

    def thay(ma, trang=None):
        (trang or ui).wait_for_function("m => document.querySelector('#pkg').innerText.includes(m)", arg=ma, timeout=15000)

    def o(trang=None):
        return tuple((trang or ui).input_value(x) for x in ("#floor", "#giamSan"))

    def dung(ten, mong, trang=None):
        T.dung(ten, o(trang) == mong, o(trang))

    # gõ trước khi mở gói đầu tiên: số vừa gõ là của gói đó
    tab.goto("about:blank")
    T.cho("chưa có gói", lambda: not T.st(T.CONG)["detected"])
    ui.goto(f"http://127.0.0.1:{T.CONG}/#prep")
    ui.wait_for_timeout(1200)
    ui.fill("#floor", "251000000")
    sang(A)
    dung("Gõ giá sàn trước khi mở gói: giữ cho gói vừa mở, hiện ở cả hai ô", ("251.000.000", "251.000.000"))
    sang(B)
    dung("Sang gói B: cả hai ô trống, không mang giá của gói A", ("", ""))
    ui.fill("#giamSan", "240000000")
    dung("Gõ ở ô Giá sàn của gói: ô của bot đổi theo", ("240.000.000", "240.000.000"))
    sang(A)
    dung("Về gói A: đúng giá của A", ("251.000.000", "251.000.000"))
    ui.fill("#floor", "252000000")
    dung("Sửa ở ô của bot: ô kia đổi theo", ("252.000.000", "252.000.000"))
    sang(B)
    dung("Sửa gói A không đụng gói B", ("240.000.000", "240.000.000"))

    # đang gõ cho B thì tab nhảy sang A: phần gõ tiếp không được rơi vào A
    ui.fill("#floor", "")
    ui.locator("#floor").press_sequentially("239")
    sang(A)
    ui.keyboard.type("000000")
    dung("Tab đổi gói lúc đang gõ: phần gõ tiếp không rơi vào gói A", ("252.000.000", "252.000.000"))

    # phiên khác (cùng tài khoản, tab khác trong cùng cửa sổ)
    k1 = T.goi(T.CONG, "phien/them", {"tk": "chinh"})["phien"]["cong"]
    T.goi(k1, "browser/open", {})
    tc = c1.new_page()
    tc.goto(T.trang(C))
    T.goi(k1, "chon_goi", {"ma": C})
    ui2 = ctx.new_page()
    ui2.on("pageerror", lambda e: loi.append(str(e)))
    ui2.goto(f"http://127.0.0.1:{k1}/#prep")
    thay(C, ui2)
    ui2.wait_for_timeout(1200)
    dung("Phiên mới, gói C: ô trống", ("", ""), ui2)
    ui2.fill("#floor", "230000000")
    ui.wait_for_timeout(1500)
    dung("Nhập giá gói C không đổi giá gói A đang mở ở phiên kia", ("252.000.000", "252.000.000"))
    ui.reload()
    thay(A)
    dung("Tải lại giao diện: giá gói A còn nguyên", ("252.000.000", "252.000.000"))
    moi = b.new_context(viewport={"width": 1280, "height": 900}).new_page()      # trình duyệt sạch, như khi đổi cổng hay hồ sơ
    moi.on("pageerror", lambda e: loi.append(str(e)))
    moi.goto(f"http://127.0.0.1:{T.CONG}/#prep")
    thay(A, moi)
    moi.wait_for_timeout(1200)
    dung("Trình duyệt mất dữ liệu: giá gói A lấy lại từ tệp", ("252.000.000", "252.000.000"), moi)
    if os.environ.get("THU_ANH"):
        moi.screenshot(path=os.environ["THU_ANH"], full_page=True)
    moi.close()
    # số sẽ chào hiện trước: trần 260 triệu, bước 500 nghìn, giá sàn gói A 252 triệu
    ui.click("#wins [data-v=chot]")
    ui2.click("#wins [data-v=all]")
    ui.wait_for_timeout(1300)
    low = T.st(T.CONG)["detected"]["gia_thap_nhat"]
    so = lambda g: int(g.inner_text("#seChao").replace(".", "").split(" ")[0])
    T.dung("Hiện trước giá chốt: sát giá sàn, đúng bước", so(ui) == 252_000_000, ui.inner_text("#pv"))
    ui.select_option("#mucChot", "buoc")
    ui.fill("#soBuocChot", "3")
    ui.wait_for_timeout(1300)
    T.dung("Hiện trước giá chốt: thấp hơn đúng 3 bước", so(ui) in (low - 1_500_000, T.st(T.CONG)["detected"]["gia_thap_nhat"] - 1_500_000), ui.inner_text("#pv"))
    T.dung("Hai gói, hai kiểu chạy khác nhau", ui.locator("#wins .on").get_attribute("data-v") == "chot" and ui2.locator("#wins .on").get_attribute("data-v") == "all")
    ui.click("#startB")
    ui2.click("#startB")
    T.cho("hai bot chạy", lambda: T.st(T.CONG)["running"] and T.st(k1)["running"], 15)
    T.dung("Mỗi bot chạy đúng giá sàn của gói mình",
           [(T.st(k)["phien"]["ma"], T.st(k)["rules"]["gia_san"]) for k in (T.CONG, k1)] == [(A, 252_000_000), (C, 230_000_000)],
           [(T.st(k)["phien"], T.st(k)["rules"]) for k in (T.CONG, k1)])
    T.dung("Giao diện không báo lỗi", not loi, loi)
    b.close()


if __name__ == "__main__":
    main()
