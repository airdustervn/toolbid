"""Thử Tool Bid tự cứu khi muasamcong lỗi giữa phiên, trên một trang mẫu – KHÔNG vào muasamcong thật.

Trang mẫu: máy chủ giữ giá và giờ đóng (tải lại không mất), màn hình 3 bước luôn mở ở bước 1, có hộp Có/Không, có đăng nhập.
Mỗi kiểu lỗi: bot đang hạng 1 → gây lỗi → đối thủ hạ giá → bot phải tự tải lại, vào lại đúng gói và chào thấp hơn đúng 1 bước.
Mọi cú bấm vào Tiếp theo, Lưu đều bị ghi lại; bài thử hỏng nếu Tool Bid bấm vào đó.
Chạy:  python build/thu_tai_lai.py [kiểu lỗi…]      (chạy ẩn, mỗi kiểu một Tool Bid riêng, 4 kiểu một lúc)
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

GOC = Path(__file__).resolve().parent.parent
MA, MA2, BUOC, TRAN, SAN = "IB2600000001", "IB2600000002", 500_000, 260_000_000, 200_000_000
DUONG = "/egp/bidonlinefe/reoffer-onl-proposals/edit/"
# dong: giờ đóng; toi/dt: giá của mình / đối thủ; nhan: mọi lần gửi giá; tai: số lần tải màn hình chào giá; loi: lỗi đang giả lập
TT = {"dong": 0.0, "toi": None, "dt": 259_000_000, "nhan": [], "tai": 0, "loi": "", "dang_nhap": True, "cam": [], "lenh": ""}

TRANG = """<!doctype html><html lang=vi><meta charset=utf-8><title>Chào giá</title><body style="font:15px Arial"><div id=goc>
<p>vn0801489463-01 Nhà thầu</p><div class=tabs><span onclick="mo(0)">Đơn dự thầu</span> <span onclick="mo(1)">Xác định trọng số đơn giá dự thầu</span>
<span onclick="mo(2)"><i>Chào giá</i></span></div><h3>%MA% - Gói thử</h3><div id=b></div>
<div id=xn style="display:none;position:fixed;inset:0;background:#0005" role=dialog><div style="background:#fff;width:380px;margin:20vh auto;padding:18px"><p id=msg></p>
<button id=khong>Không</button> <button id=co>Có</button></div></div>
<div id=ok style="display:none;position:fixed;inset:0;background:#0005" role=dialog><div style="background:#fff;width:380px;margin:20vh auto;padding:18px"><p id=okm></p><button id=dongok>Đóng</button></div></div></div>
<script>const $ = i => document.getElementById(i), f = n => n.toLocaleString('vi-VN'), cam = n => fetch('/cam', {method: 'POST', body: n});
let buoc = 0, dung = false, liet = false, S = null, kt = 0;
function mo(i) { buoc = i; $('b').innerHTML = i == 0 ? 'Cam kết <button onclick="cam(\\'Tiếp theo\\')">Tiếp theo</button>' : i == 1 ? 'Trọng số <input id=ts value=1> <button onclick="cam(\\'Lưu\\')">Lưu</button>' :
 `<p>Thời gian còn lại: <span id=h></span></p><p>Giá thấp nhất hiện tại <b id=low></b> VND</p><p>Giá trần : ${f(%TRAN%)} VND | Bước giá : ${f(%BUOC%)} VND</p>
  <p>Giá của bạn hiện tại: <b id=mine>_</b> VND <span id=hang></span></p><input id=gia placeholder="Điền tổng giá chào tại đây!"> <button id=chao>Chào giá</button>`;
  if (i == 2) { $('gia').onkeydown = e => { if (e.key === 'Enter') kt = so(); }; $('chao').onclick = () => { if (liet || $('xn').style.display !== 'none') return;
    $('msg').textContent = `Bạn có xác nhận chào giá: ${f(so())} VND ?`; $('xn').style.display = 'block'; }; ve(); } }
const so = () => +$('gia').value.replace(/,\\d+$/, '').replace(/\\D/g, '');
function ve() { if (buoc != 2 || !S || !$('h')) return; const s = Math.max(0, Math.floor(S.con)), p = x => String(x).padStart(2, '0');
  $('h').textContent = `00 Ngày : ${p(s / 3600 | 0)} Giờ : ${p(s % 3600 / 60 | 0)} Phút : ${p(s % 60)} Giây`;
  $('low').textContent = f(Math.min(S.dt, S.toi || 9e15)); $('mine').textContent = S.toi ? f(S.toi) : '_'; $('hang').textContent = S.toi ? 'Hạng ' + (S.toi < S.dt ? 1 : 2) : ''; }
$('khong').onclick = () => $('xn').style.display = 'none'; $('dongok').onclick = () => $('ok').style.display = 'none';
$('co').onclick = async () => { $('xn').style.display = 'none'; const g = so(), r = await (await fetch('/gui', {method: 'POST', body: JSON.stringify({ma: '%MA%', gia: g, kt: kt === g})})).json();
  $('okm').textContent = r.loi || `Chúc mừng bạn đã chào giá thành công! Giá của bạn hiện tại là ${f(g)} VND.`; if (!r.loi && $('gia')) $('gia').value = ''; $('ok').style.display = 'block'; };
async function nhip() { try { const r = await (await fetch('/tt')).json(); const l = r.lenh;
    if (l === 'tai') return location.reload(); if (l === 'trang') return $('goc').remove(); if (l === 'chu') return location.href = '/';
    if (l === 'login') return location.href = '/login'; if (l === 'khac') return location.href = '%KHAC%'; if (l === 'buoc2') { mo(1); $('ts').value = 'đang sửa'; }
    if (l === 'dung') dung = true; if (l === 'mat_o' && $('gia')) $('gia').remove(); if (l === 'liet') liet = true;
    if (!dung) { S = r; ve(); } } catch (e) {} setTimeout(nhip, 100); }
mo(0); nhip();</script>"""


def con():
    return TT["dong"] - time.time()


class Trang(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _gui(self, than, ma=200, kieu="text/html; charset=utf-8", them=()):
        than = than.encode()
        self.send_response(ma)
        for k, v in (("Content-Type", kieu), ("Content-Length", str(len(than))), *them):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(than)

    def do_GET(self):
        if self.path == "/tt":
            lenh, TT["lenh"] = TT["lenh"], ""
            return self._gui(json.dumps({"con": con(), "dt": TT["dt"], "toi": TT["toi"], "lenh": lenh}), kieu="application/json")
        if self.path == "/da":
            return self._gui("1" if TT["dang_nhap"] else "0")
        if self.path.startswith("/login"):
            return self._gui("<!doctype html><meta charset=utf-8><h2>Đăng nhập</h2><input type=password><script>setInterval(async () => "
                             "{ if (await (await fetch('/da')).text() == '1') location.href = '/'; }, 300)</script>")
        if self.path.startswith(DUONG):
            TT["tai"] += 1
            if TT["loi"] == "502":
                return self._gui("<html><head><title>502 Bad Gateway</title></head><body><center><h1>502 Bad Gateway</h1></center><hr>nginx</body></html>", 502)
            if TT["loi"] == "trang":
                return self._gui("<!doctype html><title></title><body></body>")
            if not TT["dang_nhap"]:
                return self._gui("", 302, them=[("Location", "/login")])
            ma, khac = (MA2, "") if "goi2" in self.path else (MA, DUONG + "goi2?step=0")
            than = TRANG
            for k, v in (("%MA%", ma), ("%KHAC%", khac), ("%TRAN%", str(TRAN)), ("%BUOC%", str(BUOC))):
                than = than.replace(k, v)
            return self._gui(than)
        self._gui("<!doctype html><meta charset=utf-8><title>Trang chủ</title><p>" +
                  ("vn0801489463-01 Nhà thầu" if TT["dang_nhap"] else "<a href=/login>Đăng nhập</a>") + "</p>")

    def do_POST(self):
        b = self.rfile.read(int(self.headers["Content-Length"])).decode()
        if self.path == "/cam":
            TT["cam"].append(b)
            return self._gui("ok")
        b = json.loads(b)
        TT["nhan"].append(dict(b, con=round(con(), 3)))
        loi = "Đã hết thời gian chào giá" if con() <= 0 else "Chưa nhấn Enter" if not b["kt"] else ""
        if not loi:
            TT["toi"] = b["gia"]
        self._gui(json.dumps({"loi": loi}), kieu="application/json")


def thu(kieu):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Trang)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    goc = f"http://127.0.0.1:{srv.server_port}"
    os.environ.update(TOOLBID_DATA=tempfile.mkdtemp(prefix="toolbid-tl-"), TOOLBID_HEADLESS="1", TOOLBID_NO_UI="1", TOOLBID_URL=goc)
    sys.path.insert(0, str(GOC / "app"))
    import toolbid_app as app
    app.ban_quyen = lambda: {"valid": True, "state": "ok", "message": ""}
    w, viec = app.WORKER, []
    goc_nhip = w._mot_nhip

    def nhip():                                  # Playwright chỉ dùng được trong luồng của Tool Bid
        while viec:
            viec.pop(0)()
        return goc_nhip()
    w._mot_nhip = nhip
    log = lambda: [f"{x['h']}: {x['b']}" for x in app.STATE["log"]]

    def cho(dk, giay, ten):
        han = time.monotonic() + giay
        while time.monotonic() < han:
            if dk():
                return
            time.sleep(0.05)
        raise AssertionError(f"[{kieu}] {ten}: quá {giay} giây.\n act={app.STATE['act']} | {app.STATE['why']} | lỗi={app.STATE['error']}\n nhận={TT['nhan']}\n " + "\n ".join(log()[:12]))

    TT["dong"] = int(time.time()) + (45 if kieu == "chot" else 40 if kieu == "sat_gio" else 300)
    w.start()
    w.q.put(("mo", None))
    cho(lambda: w.ctx and app.STATE["browser"] == "mo", 40, "mở Chrome")
    mo_tab = [False]

    def toi_goi():
        pg = w.ctx.pages[-1]
        pg.goto(goc + DUONG + "goi1?step=0")
        pg.evaluate("mo(2)")
        mo_tab[0] = True
        yield 0.3
    w.viec = toi_goi()
    cho(lambda: mo_tab[0] and app.STATE["detected"], 20, "nhận ra gói")
    w.q.put(("bat_dau", {"ma": MA, "gia_san": SAN, "kieu": "phan_ung", "che_do": "tu_dong", "khoang_nghi_giay": 0.3,
                         "chot_cuoi_giay": 5, **({"kieu": "chot", "muc_chot": "buoc", "chot_so_buoc": 1} if kieu == "chot" else {})}))
    cho(lambda: app.STATE["running"], 10, "bật bot")
    app.STATE["mode"] = "tu_dong"
    t0 = time.monotonic()

    def dt_ha():                                 # đối thủ xuống dưới giá thấp nhất 1 bước
        TT["dt"] = min(TT["dt"], TT["toi"] or 9e15) - BUOC

    if kieu == "chot":
        cho(lambda: con() < 32, 20, "chờ")
        assert not TT["nhan"], TT["nhan"]
        TT["lenh"] = "trang"
        cho(lambda: any("Đã vào lại" in x for x in log()), 12, "vào lại màn hình")
        cho(lambda: not app.STATE["running"], 45, "hết phiên")
        assert len(TT["nhan"]) == 1 and 0 < TT["nhan"][0]["con"] <= 1.1, (TT["nhan"], log())
        print(f"ĐẠT: chot, gửi giá khi còn {TT['nhan'][0]['con']} giây", flush=True)
        return
    cho(lambda: TT["toi"] == TT["dt"] - BUOC, 15, "lượt chào đầu")
    cho(lambda: "hạng 1" in (app.STATE["act"] + app.STATE["why"]).lower(), 10, "hạng 1")

    if kieu == "sat_gio":
        cho(lambda: con() < 12, 60, "chờ sát giờ")
        n = TT["tai"]
        TT["lenh"] = "mat_o"
        w.q.put(("tai_lai", None))
        cho(lambda: con() < 1, 15, "chờ hết giờ")
        assert TT["tai"] == n, "tải lại khi còn dưới 15 giây mà trang vẫn đọc được"
        cho(lambda: not app.STATE["running"], 15, "kết thúc phiên")
        return print("ĐẠT: sat_gio, không tải lại khi còn dưới 15 giây", flush=True)
    if kieu == "dung_lai":
        TT["loi"] = "502"
        TT["lenh"] = "tai"
        cho(lambda: w.ph, 10, "bắt đầu tải lại")
        time.sleep(2)
        w.q.put(("dung", None))
        cho(lambda: not app.STATE["running"], 10, "dừng được khi đang tải lại")
        time.sleep(1)
        n = TT["tai"]
        time.sleep(3)
        assert TT["tai"] == n and w.ph is None, "đã bấm dừng mà vẫn tải lại"
        return print("ĐẠT: dung_lai, bấm Dừng là ngưng tải lại ngay", flush=True)
    if kieu == "goi_khac":
        TT["lenh"] = "khac"                      # người dùng mở gói khác ở tab này: bot mở tab riêng cho gói của mình
        time.sleep(0.4)
        dt_ha()
        cho(lambda: TT["toi"] == TT["dt"] - BUOC, 15, "chào tiếp ở tab riêng")
        dc = []
        viec.append(lambda: dc.append([p.url for p in w.ctx.pages]))
        cho(lambda: dc, 5, "xem tab")
        assert any("goi2" in u for u in dc[0]), ("giành tab người dùng đang xem gói khác", dc)
        assert not [x for x in TT["nhan"] if x["ma"] != MA], TT["nhan"]
        return print("ĐẠT: goi_khac, không giành tab, không chào nhầm gói", flush=True)

    lan, giay, t = len(TT["nhan"]), 15, time.monotonic()
    if kieu == "502":
        TT["loi"], TT["lenh"], giay = "502", "tai", 20
        threading.Timer(4, lambda: TT.update(loi="")).start()
    elif kieu == "trang_lau":                    # tải lại vài lần vẫn trắng
        TT["loi"], TT["lenh"], giay = "trang", "tai", 40
        threading.Timer(14, lambda: TT.update(loi="")).start()
    elif kieu == "login":
        TT["dang_nhap"], TT["lenh"], giay = False, "login", 40
        threading.Timer(10, lambda: TT.update(dang_nhap=True)).start()
    elif kieu == "dong_tab":
        viec.append(lambda: (w.ctx.new_page(), w.page_mh.page.close()))
    elif kieu == "dong_chrome":
        giay = 40
        viec.append(lambda: w.ctx.close())
    elif kieu == "nut":                          # người dùng bấm "Tải lại trang chào giá"
        w.q.put(("tai_lai", None))
    else:
        TT["lenh"] = kieu
        giay = 45 if kieu == "liet" else giay
    time.sleep(0.4)
    dt_ha()
    dich = TT["dt"] - BUOC
    cho(lambda: TT["toi"] == dich, giay, "chào lại sau khi lỗi")
    mat = time.monotonic() - t
    if kieu == "login":
        assert any("đăng nhập" in x for x in log()), log()
    if kieu == "buoc2":                          # người dùng đang sửa trọng số: bot dùng tab riêng, không đụng tab này
        con_sua = []
        viec.append(lambda: con_sua.append([p.evaluate("document.getElementById('ts')?.value || ''") for p in w.ctx.pages]))
        cho(lambda: con_sua, 5, "xem tab")
        assert "đang sửa" in con_sua[0], con_sua
    time.sleep(1.5)
    dt_ha()                                      # chạy tiếp bình thường sau khi cứu
    cho(lambda: TT["toi"] == TT["dt"] - BUOC, 10, "lượt chào kế tiếp")
    time.sleep(1.5)
    gia = [x["gia"] for x in TT["nhan"]]
    assert len(gia) == lan + 2 and len(set(gia)) == len(gia) and min(gia) >= SAN, gia
    assert any("Đã vào lại" in x for x in log()), log()
    print(f"ĐẠT: {kieu}, chào lại sau {mat:.1f} giây kể từ lúc lỗi", flush=True)


CAC_KIEU = ["502", "trang", "trang_lau", "dung", "mat_o", "liet", "chu", "login", "dong_tab", "dong_chrome", "nut", "buoc2",
            "goi_khac", "dung_lai", "sat_gio", "chot"]


def main():
    kieu = sys.argv[1:] or CAC_KIEU
    if len(kieu) == 1:
        try:
            thu(kieu[0])
            assert not TT["cam"], f"đã bấm nút bị cấm: {TT['cam']}"
        except BaseException:
            import traceback
            traceback.print_exc()
            sys.stderr.flush()
            os._exit(1)
        sys.stdout.flush()
        os._exit(0)
    with ThreadPoolExecutor(4) as nhom:
        kq = list(nhom.map(lambda k: subprocess.run([sys.executable, __file__, k], timeout=300).returncode, kieu))
    hong = [k for k, m in zip(kieu, kq) if m]
    print("HỎNG: " + ", ".join(hong) if hong else f"ĐẠT cả {len(kieu)} kiểu", flush=True)
    sys.exit(1 if hong else 0)


if __name__ == "__main__":
    main()
