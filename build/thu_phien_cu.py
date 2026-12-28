"""Thử: phiên đăng nhập cũ đã hết hạn không được làm Chrome tải lại trang mãi (màn hình chớp khoảng 1 giây một lần).

Trang mẫu làm như trang thật khi phiên hết hạn: thấy khóa cũ thì xóa sạch bộ nhớ trang rồi tự chuyển trang.
Kiểu "ket": đăng nhập hỏng nằm sẵn trong Chrome (cookie), trang tự lặp dù Tool Bid không làm gì: Tool Bid phải tự dọn.
Kiểu "mai": dọn rồi trang vẫn lặp: Tool Bid phải dừng tab đó.
Phiên còn hạn thì phải được nạp lại đủ cho lần tải đầu.
Chạy:  python build/thu_phien_cu.py      (Linux: xvfb-run -a python build/thu_phien_cu.py)
"""
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LAN_TAI, THAY = [], []
TRANG = b"""<!doctype html><meta charset=utf-8><h1>Trang</h1><script>
fetch('/thay?' + localStorage.token + '-' + sessionStorage.token);
if (localStorage.token === 'cu' || sessionStorage.token === 'cu') {
  localStorage.clear(); sessionStorage.clear(); setTimeout(() => location.href = '/', 700); }</script>"""


KET = """<!doctype html><meta charset=utf-8><h1>Lặp</h1><script>setTimeout(() => location.href = '/', 700)</script>""".encode()
KIEU = [""]


class Trang(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/":
            LAN_TAI.append(time.monotonic())
        elif self.path.startswith("/thay?"):
            THAY.append(self.path[6:])
        lap = KIEU[0] == "mai" or KIEU[0] == "ket" and "sid=hong" in (self.headers.get("Cookie") or "")
        than = KET if lap else TRANG
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(than)))
        self.end_headers()
        self.wfile.write(than)


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Trang)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    goc = f"http://127.0.0.1:{srv.server_port}"
    os.environ.update(TOOLBID_DATA=tempfile.mkdtemp(prefix="toolbid-pc-"), TOOLBID_URL=goc + "/", TOOLBID_NO_UI="1")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
    import toolbid_app as app
    if os.environ.get("THU_CHROME"):
        app.tim_chrome = lambda: os.environ["THU_CHROME"]
    w = app.WORKER
    KIEU[0] = sys.argv[1] if len(sys.argv) > 1 else ""
    w._file_phien().write_text(json.dumps({
        "cookies": [{"name": "sid", "value": "hong", "domain": "127.0.0.1", "path": "/", "expires": -1, "httpOnly": True,
                     "secure": False, "sameSite": "Lax"}] if KIEU[0] else [], "origins": [{"origin": goc, "localStorage": [{"name": "token", "value": "cu"}]}],
        "session_storage": {goc: {"token": "cu"}}}), encoding="utf-8")
    w.start()
    w.q.put(("mo", None))
    for _ in range(120):
        if app.STATE["browser"] == "mo" or app.STATE["error"]:
            break
        time.sleep(0.25)
    assert app.STATE["browser"] == "mo", app.STATE["error"]
    if KIEU[0]:
        time.sleep(18 if KIEU[0] == "ket" else 40)
        n = len(LAN_TAI)
        time.sleep(6)
        print(f"[{KIEU[0]}] tải {n} lần rồi thêm {len(LAN_TAI) - n} lần trong 6 giây cuối; báo: {app.STATE['error']}")
        assert len(LAN_TAI) - n <= 1, "trang vẫn tự tải lại"
        assert ("đăng nhập lại" if KIEU[0] == "ket" else "đã dừng tab") in app.STATE["error"], app.STATE["error"]
        print("ĐẠT")
        w.q.put(("dong", None))
        time.sleep(2)
        sys.stdout.flush()
        os._exit(0)
    time.sleep(10)
    print(f"Số lần tải trang trong 10 giây: {len(LAN_TAI)}; trang thấy: {THAY}")
    w.q.put(("dong", None))
    time.sleep(2)
    assert THAY and THAY[0] == "cu-cu", "phiên cũ không được nạp cho lần tải đầu"
    assert len(LAN_TAI) <= 3, "trang tự tải lại liên tục: màn hình Chrome sẽ chớp"
    print("ĐẠT")
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
