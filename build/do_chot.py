"""Đo giờ chốt trên trang giả lập: máy chủ nhận giá còn bao nhiêu giây trước giờ đóng, với nhiều mức trễ mạng.

  python build/do_chot.py <trễ khứ hồi ms,...> <số lần> [tình huống]
  tình huống: thuong | chap_chon | dong_hop | bam_truot | khong_hoi | ve_cham (trang vẽ đồng hồ mỗi giây) | khong_gio (máy chủ không trả giờ)
              | dt3 (ba bot đối thủ, giá không nằm trên lưới bước của mình) | dt3_buoc (mức chốt: thấp hơn 2 bước)
              | dt3_all (Suốt phiên) | bi_vuot (Suốt phiên, bị vượt ở giây cuối)

Giờ máy chủ mẫu lệch 0,37 giây so với giờ máy này; Tool Bid phải tự đo ra như trên mạng thật. In một dòng JSON mỗi lần.
"""
import json
import os
import random
import sys
import tempfile
import threading
import time
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

GOC = Path(__file__).resolve().parent.parent
os.environ.update(TOOLBID_DEMO="1", TOOLBID_DATA=tempfile.mkdtemp(prefix="toolbid-do-"))
sys.path.insert(0, str(GOC / "app"))
import toolbid_app as app
from playwright.sync_api import sync_playwright

LECH, TRE = 0.37, {"s": 0.0, "jit": 0.0}
MA = "IB2600000001"


class May(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _tl(self, than=b""):
        self.send_response_only(200)
        if self.gio:
            self.send_header("Date", self.gio)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(than)))
        self.end_headers()
        self.wfile.write(than)

    def do_GET(self):
        self.gio = formatdate(usegmt=True)
        self._tl((GOC / "app" / "mock_muasamcong.html").read_bytes())

    def do_HEAD(self):                         # hỏi giờ: trễ một chiều đi, đọc giờ, trễ một chiều về
        time.sleep(TRE["s"] + random.random() * TRE["jit"])
        self.gio = formatdate(time.time() + LECH, usegmt=True) if TRE.get("co_gio") else ""
        time.sleep(TRE["s"] + random.random() * TRE["jit"])
        self._tl()


def main():
    muc, so_lan = [int(x) for x in sys.argv[1].split(",")], int(sys.argv[2])
    kieu = sys.argv[3] if len(sys.argv) > 3 else "thuong"
    srv = ThreadingHTTPServer(("127.0.0.1", 0), May)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        pg = p.chromium.launch(channel="chrome", args=app.CHROME_ARGS).new_page()
        for i in range(so_lan):
            for rtt in muc:
                TRE.update(s=rtt / 2000, jit=rtt / 2000 if kieu == "chap_chon" else 0.0, co_gio=kieu != "khong_gio")
                w = app.BrowserWorker()
                w.ctx = pg.context
                dai = float(os.environ.get("DAI", 24)) + random.random()
                # giờ đóng tròn giây theo giờ máy chủ, như phiên thật
                dong = int(time.time() + LECH + dai)
                dong = (dong - (dong % 60 == 59)) * 1000      # Tool Bid coi giờ sát phút là tròn phút: bỏ giây 59
                q = f"ma={MA}&dong={dong}&skew={int(LECH * 1000)}&tre={rtt // 2}&jit={int(TRE['jit'] * 1000)}"
                q += {"dong_hop": "&dong_hop=1", "bam_truot": "&mat_lan_dau=1", "khong_hoi": "&xac_nhan=0", "ve_cham": f"&nhip_ve={random.randint(900, 1000)}"}.get(kieu, "")
                if kieu == "bi_vuot":
                    q += "&ban_cuoi=0.95&san_b=250000000&san_doi_thu=259000000&dt=259000000"
                if kieu.startswith("dt3"):      # một bot hạ ngay khi bị vượt, hai bot chào sát giờ
                    q += "&nhip=9999&dt=258300000&dt_buoc=700000&dt_bot=phan:3:247000000,sat:0.62:241000000,sat:0.35:241000000"
                    if random.random() < 0.5:
                        q += "&phai_thap=1"
                pg.goto(f"http://127.0.0.1:{srv.server_port}/?{q}")
                app.STATE["log"].clear()
                w._bat_dau({"ma": MA, "gia_san": 240_000_000, "kieu": "phan_ung" if kieu in ("bi_vuot", "dt3_all") else "chot",
                            "muc_chot": "buoc" if kieu == "dt3_buoc" else "san", "chot_so_buoc": 2, "che_do": "tu_dong",
                            "truoc_gio_dong_giay": float(os.environ.get("TRUOC", 0.5)), "chot_cuoi_giay": 5})
                app.STATE["mode"] = "tu_dong"
                while w.rules and time.time() + LECH < dong / 1000 + 4:
                    time.sleep(w._mot_nhip())
                ds = pg.evaluate("__nhan()")
                nhan = [x["con_lai"] for x in ds]
                toi = next((x for x in pg.evaluate("__ketQua()") if x["ai"] == "Tôi"), None)
                print(json.dumps({"kieu": kieu, "rtt": rtt, "nhan": nhan, "gia_gui": [x["gia"] for x in ds], "thang": pg.evaluate("rank().slice(0, 3).map(b => b.ai + ' ' + b.gia)"), "duoc": bool(toi), "gia": toi and toi["gia"], "hang1": pg.evaluate("hangCua('Tôi')") == 1,
                                  "loi": app.STATE["error"], "log": [x["h"] + ": " + x["b"][:220] for x in app.STATE["log"] if x["do"] or os.environ.get("CHI_TIET")][:9]}, ensure_ascii=False), flush=True)
                if w.rules:
                    w._ket_thuc(None, "đo xong")


if __name__ == "__main__":
    main()
