"""Thử: lúc nằm chờ, Tool Bid không được tự mở/đóng tab trong Chrome (làm màn hình chớp).

Mở Chrome thật (có cửa sổ), đi qua trang "đăng nhập" rồi sang trang chính ở địa chỉ khác như muasamcong,
sau đó đếm số tab mới sinh ra trong 20 giây và kiểm tra phiên đăng nhập vẫn được lưu đủ.
Chạy:  python build/thu_chop_tab.py      (Linux: xvfb-run -a python build/thu_chop_tab.py)
"""
import functools
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

GIAY = 20


class Trang(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        chinh = self.server.trang_chinh
        js = f"localStorage.setItem('khoa', '{'dang_nhap' if chinh else 'chinh'}');"
        if chinh:
            js += f"setTimeout(() => location.href = '{chinh}', 7000);"
        else:
            js += "sessionStorage.setItem('phien', 'abc');"
        than = f"<meta charset=utf-8><h1>Trang thử</h1><script>{js}</script>".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Set-Cookie", "JSESSIONID=thu; Path=/")
        self.send_header("Content-Length", str(len(than)))
        self.end_headers()
        self.wfile.write(than)


def may_chu(trang_chinh=None):
    s = ThreadingHTTPServer(("127.0.0.1", 0), Trang)
    s.trang_chinh = trang_chinh
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{s.server_port}"


def main():
    chinh = may_chu()
    dang_nhap = may_chu(chinh + "/")
    os.environ["TOOLBID_DATA"] = tempfile.mkdtemp(prefix="toolbid-thu-")
    os.environ["TOOLBID_URL"] = dang_nhap + "/"
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
    import toolbid_app as app
    if os.environ.get("THU_CHROME"):
        app.tim_chrome = lambda: os.environ["THU_CHROME"]

    w, tab_moi = app.WORKER, []
    mo_goc = w._mo

    @functools.wraps(mo_goc)
    def mo():
        mo_goc()
        # Hỏi thẳng Chrome: tab tạm do Playwright tự mở không hiện trong sự kiện "page" của nó.
        cdp = w.browser.new_browser_cdp_session()
        cdp.send("Target.setDiscoverTargets", {"discover": True})
        w.ctx.pages[0].wait_for_timeout(300)       # bỏ qua danh sách tab đang có sẵn
        cdp.on("Target.targetCreated", lambda e: e["targetInfo"]["type"] == "page" and
               tab_moi.append(time.monotonic()))
    w._mo = mo
    w.start()
    w.q.put(("mo", None))
    for _ in range(120):
        if app.STATE["browser"] == "mo" or app.STATE["error"]:
            break
        time.sleep(0.25)
    assert app.STATE["browser"] == "mo", app.STATE["error"]
    time.sleep(GIAY)
    f = Path(os.environ["TOOLBID_DATA"]) / "phien_dang_nhap.json"
    luu = json.loads(f.read_text(encoding="utf-8"))
    w.q.put(("dong", None))
    time.sleep(3)

    ls = {o["origin"]: {i["name"]: i["value"] for i in o["localStorage"]} for o in luu["origins"]}
    print(f"Tab tự mở trong {GIAY} giây: {len(tab_moi)}")
    print("Đã lưu:", ls, luu["session_storage"], [c["name"] for c in luu["cookies"]])
    assert ls.get(dang_nhap) == {"khoa": "dang_nhap"} and ls.get(chinh) == {"khoa": "chinh"}
    assert luu["session_storage"].get(chinh, {}).get("phien") == "abc"
    assert any(c["name"] == "JSESSIONID" for c in luu["cookies"])
    assert not tab_moi, "Tool Bid tự mở tab khi nằm chờ: màn hình Chrome sẽ chớp"
    print("ĐẠT")


if __name__ == "__main__":
    main()
