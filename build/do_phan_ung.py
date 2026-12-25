"""Đo tốc độ phản ứng khi bị vượt (Suốt phiên): từ lúc đối thủ hạ giá tới lúc máy chủ mẫu nhận giá mới của mình.

  python build/do_phan_ung.py [số lần] [số phần tử trên trang]      APP=<thư mục app khác> để so với bản cũ
Trang mẫu bật các chi tiết của phiên thật 25/12/2026: ô giá đổi dạng sau Enter, hộp Có/Không, màn chờ, hộp chúc mừng hiện
sau, đồng hồ làm tròn XUỐNG (hiện 00 giây suốt giây cuối cùng). Lần hạ giá cuối nằm trong giây cuối đó.
"""
import json
import os
import statistics as tk
import sys
import tempfile
import time
from pathlib import Path

GOC = Path(__file__).resolve().parent.parent
APP = Path(os.environ.get("APP", GOC / "app"))
os.environ.update(TOOLBID_DEMO="1", TOOLBID_DATA=tempfile.mkdtemp(prefix="toolbid-do-"))
sys.path.insert(0, str(APP))
import toolbid_app as app
from playwright.sync_api import sync_playwright

LUC = [15.3, 9.1, 5.2, 2.45, 0.7]


def main():
    so_lan, nang = int(sys.argv[1]) if len(sys.argv) > 1 else 3, int(sys.argv[2]) if len(sys.argv) > 2 else 4000
    kq = {x: [] for x in LUC}
    loi = 0
    with sync_playwright() as p:
        pg = p.chromium.launch(channel="chrome", args=app.CHROME_ARGS).new_page()
        for _ in range(so_lan):
            w = app.BrowserWorker()
            w.ctx = pg.context
            dong = (int(time.time()) + 19) * 1000
            pg.goto((APP / "mock_muasamcong.html").as_uri() + f"?ma=IB2600000001&dong={dong}&that=1&nang={nang}&nhip=9999&dt=259000000"
                    f"&tre={os.environ.get('TRE', 0)}&dt_luc={','.join(map(str, LUC))}")
            app.STATE["log"].clear()
            w._bat_dau({"ma": "IB2600000001", "gia_san": 200_000_000, "kieu": "phan_ung", "che_do": "tu_dong", "chot_cuoi_giay": 5})
            app.STATE["mode"] = "tu_dong"
            while w.rules and time.time() < dong / 1000 + 3:
                time.sleep(w._mot_nhip())
            dt, nhan = pg.evaluate("__dt"), pg.evaluate("__nhan()")
            for luc, d in zip(LUC, dt):
                dap = [x for x in nhan if x["gia"] == d["gia"] - 500_000 and x["con_lai"] > 0]
                kq[luc].append(round((d["con_lai"] - dap[0]["con_lai"]) * 1000) if dap else None)
            gia = [x["gia"] for x in nhan]
            sai = len(gia) != len(set(gia)) or any(g not in [d["gia"] - 500_000 for d in dt] + [258_500_000] for g in gia)
            hang1 = pg.evaluate("hangCua('Tôi')") == 1
            loi += sai or not hang1
            print(json.dumps({"hang1": hang1, "chao_thua": sai, "nhan": nhan, "loi": [x["h"] + ": " + x["b"][:160] for x in app.STATE["log"] if x["do"] and x["h"] != "Bị vượt"]}, ensure_ascii=False), flush=True)
            if w.rules:
                w._ket_thuc(None, "đo xong")
    for luc, ds in kq.items():
        co = [x for x in ds if x is not None]
        print(f"đối thủ hạ giá lúc còn {luc:>5} giây: chào lại kịp {len(co)}/{len(ds)}" + (f", mất {tk.median(co):.0f} ms (chậm nhất {max(co)} ms)" if co else ""))
    sys.exit(1 if loi and "APP" not in os.environ else 0)


if __name__ == "__main__":
    main()
