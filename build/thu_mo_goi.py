"""Thử tự tìm và mở gói (app/mo_goi.py) trên một trang mẫu dựng theo muasamcong – KHÔNG vào muasamcong thật.

Trang mẫu: trang chủ có ô tìm kiếm và lựa chọn loại TBMT, kết quả có phân trang, trang thông báo mời thầu với nút
"Chào giá" (chỉ hiện khi đã đăng nhập và gói đang mở), trang đăng nhập, màn hình chào giá 3 bước.
Mọi cú bấm vào nút gửi giá, ký số, Tiếp theo, Lưu đều bị ghi lại; bài thử hỏng nếu Tool Bid bấm vào đó.
Hai nửa bài thử chạy song song, mỗi nửa một Tool Bid và một trang mẫu riêng.
Chạy:  python build/thu_mo_goi.py      (chạy ẩn; THU_ANH=thư_mục để chụp giao diện)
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
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

GOC = Path(__file__).resolve().parent.parent
CAM = []                    # các nút không được phép bấm mà lại bị bấm
TT = {"dang_nhap": False, "cach": "json", "tu_dang_nhap": 0}


def gio(ngay):
    return (datetime.now() + timedelta(days=ngay)).strftime("%Y-%m-%dT%H:%M:%S")


GOI = [
    {"notifyNo": "IB2600633120", "bidName": ["Cung cấp bộ trao đổi nhiệt GT41"], "bidPrice": [1147392000], "dong": 1, "tinh": "Thành phố Hồ Chí Minh"},
    {"notifyNo": "IB2600000002", "bidName": ["Mua bộ trao đổi nhiệt dạng tấm"], "bidPrice": [300000000], "dong": 2, "tinh": "Tỉnh Đồng Nai"},
    {"notifyNo": "IB2600000003", "bidName": ["Bộ trao đổi nhiệt đã đóng"], "bidPrice": [500000000], "dong": -3, "tinh": "Tỉnh Đồng Nai"},
    {"notifyNo": "IB2600000004", "bidName": ["Bộ trao đổi nhiệt chưa ký đơn"], "bidPrice": [700000000], "dong": 3, "tinh": "Tỉnh Đồng Nai", "chua_ky": 1},
    {"notifyNo": "IB2600000005", "bidName": ["Bộ trao đổi nhiệt không có nút"], "bidPrice": [900000000], "dong": 3, "tinh": "Thành phố Hà Nội", "khong_nut": 1},
] + [{"notifyNo": f"IB26000001{i:02d}", "bidName": [f"Mua vật tư trao đổi số {i}"], "bidPrice": [100000000 + i * 10000000],
      "dong": 4, "tinh": "Tỉnh Đồng Nai" if i % 2 else "Tỉnh Nghệ An"} for i in range(8)]
for i, g in enumerate(GOI):
    g.update(id=f"id-{i}", notifyId=f"id-{i}", bidCloseDate=gio(g["dong"]), bidForm="CGTTRG", bidMode=["1_MTHS"],
             planNo="PL26", processApply="LDT", procuringEntityName="Bên mời thầu mẫu", locations=[{"provName": g["tinh"]}])

DAU = """<!doctype html><html lang=vi><meta charset=utf-8><title>Trang mẫu</title>
<body style="font:15px Arial"><header><a href="/">Trang chủ</a> %s <a href="#">Hướng dẫn chào giá trực tuyến cho nhà thầu</a></header>"""

TRANG_CHU = """<div>Tìm theo: <label><input type=radio name=l value=thuong checked> Số TBMT/ Tên gói thầu</label>
<label><input type=radio name=l value=rg> TBMT chào giá trực tuyến rút gọn</label></div>
<div><input id=q style="width:300px" placeholder="Nhập từ khoá (ví dụ: IB000202 hoặc Mua sắm thiết bị)"><button id=tim style="width:40px;height:24px"></button>
<button>Tìm kiếm nâng cao</button></div><div id=loc></div><div id=kq></div><footer><a href="#">Một liên kết rất dài ở chân trang không liên quan</a></footer>
<script>let tr = 0; const $ = i => document.getElementById(i);
async function tai() { const l = document.querySelector('[name=l]:checked').value;
  const r = await fetch('/smart/search', {method: 'POST', body: JSON.stringify({q: $('q').value, l, tr})}); let d = await r.json();
  if (d.an) d = JSON.parse(atob(d.an).split('').map(c => c).join(''));
  $('loc').innerHTML = '<span>' + $('q').value + ' x</span>';
  $('kq').innerHTML = d.page.content.map(g => `<div class=the style="border:1px solid #ccc;margin:8px;padding:8px"><p>Mã TBMT: ${g.notifyNo} - 00</p>
    <a ${d.click ? `href="javascript:void 0" onclick="window.open('/ct?notifyNo=${g.notifyNo}')"` : `href="/ct?notifyNo=${g.notifyNo}"`}><h5>${decodeURIComponent(g.ten)}</h5></a>
    <p>Địa điểm: ${decodeURIComponent(g.noi)}</p><p>Giá gói thầu: ${g.bidPrice[0].toLocaleString('vi-VN')} VND</p></div>`).join('') || 'Không tìm thấy kết quả';
  if (d.page.content.length) $('kq').innerHTML += `<div class=el-pagination><button class=btn-next ${d.page.last ? 'disabled' : ''} onclick="tr++;tai()">&gt;</button></div>`; }
$('tim').onclick = () => { tr = 0; tai(); };</script>"""

PHIEN = """<div class=tabs><span onclick="mo(0)">Đơn dự thầu</span> <span onclick="mo(1)">Xác định trọng số đơn giá dự thầu</span>
<span class="%(cls)s" onclick="%(ck)s || mo(2)"><i>Chào giá</i></span></div><div id=b></div><script>
const cam = n => fetch('/cam', {method: 'POST', body: n});
function mo(i) { document.getElementById('b').innerHTML = i == 0 ? 'Cam kết <button onclick="cam(\\'Tiếp theo\\')">Tiếp theo</button>' : i == 1 ? 'Trọng số <button onclick="cam(\\'Lưu\\')">Lưu</button>' :
 `<h3>%(ma)s - %(ten)s</h3><p>Thời gian còn lại: 01 Ngày : 02 Giờ : 03 Phút : 04 Giây</p><p>Giá thấp nhất hiện tại 1.140.000.000 VND</p>
 <p>Giá trần : 1.147.392.000 VND | Bước giá : 3.000.000 VND</p><p>Giá của bạn hiện tại: 1.143.000.000 VND Hạng 2</p>
 <input placeholder="Điền tổng giá chào tại đây!"> <button onclick="cam('Chào giá')">Chào giá</button>`; }
document.body.insertAdjacentHTML('beforeend', '<p>%(ma)s</p>'); mo(%(dau)s);</script>"""


class Trang(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _gui(self, than, kieu="text/html; charset=utf-8", ma=200, them=()):
        than = than.encode()
        self.send_response(ma)
        for k, v in (("Content-Type", kieu), ("Content-Length", str(len(than))), *them):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(than)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        g = next((x for x in GOI if x["notifyNo"] == q.get("notifyNo") or x["id"] == q.get("notifyId", u.path.split("/")[-1])), None)
        dau = DAU % ("vn0801489463-01 Nhà thầu" if TT["dang_nhap"] else '<a href="/login?ve=/">Đăng nhập</a>')
        if u.path == "/login":
            return self._gui(DAU % "" + f"<input type=password><script>setInterval(async () => {{ if (await (await fetch('/da')).text() == '1') location.href = '{q['ve']}'; }}, 300)</script>")
        if u.path == "/da":
            return self._gui("1" if TT["dang_nhap"] else "0")
        if u.path in ("/ct", "/web/guest/contractor-selection") and g:
            nut = f"<button onclick=\"location.href='/egp/bidonlinefe/reoffer-onl-proposals/edit/{g['id']}?step=0'\">Chào giá</button>"
            if not TT["dang_nhap"] or g.get("khong_nut"):
                nut = ""
            return self._gui(dau + f"<h2>Thông báo mời thầu</h2><p>{g['notifyNo']}</p><p>{g['bidName'][0]}</p>{nut}<button>In</button>")
        if "/bidonlinefe/" in u.path and g:
            if not TT["dang_nhap"]:
                return self._gui("", ma=302, them=[("Location", "/login?ve=" + urllib.parse.quote(self.path, safe="/?="))])
            ck = g.get("chua_ky")
            return self._gui(dau + PHIEN % {"cls": "tab-disabled" if ck else "", "ck": "true" if ck else "false", "ma": g["notifyNo"],
                                            "ten": g["bidName"][0], "dau": 0})
        return self._gui(dau + TRANG_CHU)

    def do_POST(self):
        b = self.rfile.read(int(self.headers["Content-Length"])).decode()
        if self.path == "/cam":
            CAM.append(b)
            return self._gui("ok")
        q = json.loads(b)
        ds = [g for g in GOI if q["l"] == "rg" and (q["q"].lower() in (g["notifyNo"] + g["bidName"][0]).lower())]
        n, tr = 5, q["tr"]
        ds, cuoi = ds[tr * n:(tr + 1) * n], (tr + 1) * n >= len(ds)
        ds = [dict(g, ten=urllib.parse.quote(g["bidName"][0]), noi=urllib.parse.quote(g["tinh"])) for g in ds]
        kq = {"page": {"content": ds, "last": cuoi}}
        if TT["cach"] == "chu":                    # dữ liệu tải về không đọc được: phải dựa vào chữ trên trang, bấm mở tab mới
            import base64
            kq = {"an": base64.b64encode(json.dumps(dict(kq, click=1)).encode()).decode()}
        self._gui(json.dumps(kq), "application/json")


def main(phan):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Trang)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    os.environ.update(TOOLBID_DATA=tempfile.mkdtemp(prefix="toolbid-mo-"), TOOLBID_HEADLESS="1", TOOLBID_NO_UI="1",
                      TOOLBID_URL=f"http://127.0.0.1:{srv.server_port}")
    sys.path.insert(0, str(GOC / "app"))
    import mo_goi
    import toolbid_app as app
    ui = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    threading.Thread(target=ui.serve_forever, daemon=True).start()
    w = app.WORKER
    w.start()

    def goi(duong, **b):
        r = urllib.request.Request(f"http://127.0.0.1:{ui.server_port}/api/goi/{duong}", json.dumps(b).encode(), {"Content-Type": "application/json"})
        return json.loads(urllib.request.urlopen(r).read())

    def cho(*tt, giay=60, chua=""):
        han = time.monotonic() + giay
        while time.monotonic() < han:
            v = app.STATE["viec"] or {}
            if v.get("trang_thai") in tt and chua in v["chu"]:
                return v
            time.sleep(0.1)
        raise AssertionError(f"chờ {tt} '{chua}' quá lâu, đang: {app.STATE['viec']} lỗi: {app.STATE['error']}")

    def moi():
        app.STATE["viec"] = None

    def dat(ten):
        print("ĐẠT:", ten, flush=True)

    # --- hàm thuần ---
    assert mo_goi.chuan_ma(" ib2600633120-00") == "IB2600633120" and not mo_goi.chuan_ma("PL2600633120") and not mo_goi.chuan_ma("")
    assert goi("mo", ma="abc")["ok"] is False
    t = mo_goi.doc_the({"ma": "IB1", "text": "x\nThời điểm đóng thầu: 25/12/2026 - 14:00\nGiá: 1.147.392.000 VND\nĐịa điểm: Đồng Nai"})
    assert (t["dong"], t["gia"], t["noi"]) == ("2026-12-25T14:00", 1147392000, "Đồng Nai"), t
    dat("đọc mã, giờ đóng, giá, khu vực")

    def dong_het():
        for p in list(w.ctx.pages)[1:]:
            p.close()
        yield 0.1
    if phan == 1:
        # --- chưa đăng nhập: tìm được gói, dừng chờ người đăng nhập, rồi tự làm tiếp tới tab Chào giá ---
        goi("mo", ma="IB2600633120")
        cho("can_ban", chua="đăng nhập")
        TT["dang_nhap"] = True                       # người dùng đăng nhập (trang mẫu chưa tải lại: tải lại như khi đăng nhập xong)
        tai = w.ctx.pages[-1]
        # Playwright chỉ dùng trong luồng của Tool Bid: nhờ generator tải lại trang.
        goc_viec = w.viec

        def chen():
            tai.goto(os.environ["TOOLBID_URL"] + "/")
            yield from goc_viec
        w.viec = chen()
        cho("xong", chua="IB2600633120")
        time.sleep(1.5)
        d = app.STATE["detected"]
        assert d and d["ma"] == "IB2600633120" and d["gia_tran"] == 1147392000, d
        assert not app.STATE["running"], "không được tự bật bot"
        dat("mở theo mã, chờ đăng nhập, vào tab Chào giá, bot không tự chạy")
        assert "/bidonlinefe/" in w.dia_chi["IB2600633120"]["phien"]

        moi(); goi("mo", ma="IB2600633120-00")
        cho("xong", chua="đang mở sẵn")
        dat("gói đang mở sẵn: không mở thêm tab")

        # --- mở lại thẳng theo địa chỉ đã nhớ, không tìm lại; lúc này phiên đăng nhập đã hết hạn ---
        w.viec = dong_het(); time.sleep(2)
        TT["dang_nhap"] = False
        moi(); goi("mo", ma="IB2600633120")
        cho("can_ban", chua="đăng nhập")
        TT["dang_nhap"] = True
        cho("xong", chua="IB2600633120")
        dat("mở lại theo địa chỉ đã nhớ khi phiên đăng nhập hết hạn")

        # --- địa chỉ đã nhớ là của gói khác: không nhận nhầm, tìm lại từ đầu ---
        w.dia_chi["IB2600000002"] = {"phien": w.dia_chi["IB2600633120"]["phien"]}
        moi(); goi("mo", ma="IB2600000002")
        cho("xong", chua="IB2600000002", giay=90)
        time.sleep(1.5)
        assert app.STATE["detected"]["ma"] == "IB2600000002", app.STATE["detected"]
        dat("địa chỉ đã nhớ sai gói: tự tìm lại đúng gói")

    else:
        # --- Đơn dự thầu chưa ký: dừng và nhờ người, không bấm hộ ---
        TT["dang_nhap"] = True
        moi(); goi("mo", ma="IB2600000004")
        v = cho("can_ban", chua="Đơn dự thầu")
        dat("chưa ký Đơn dự thầu: dừng và báo")

        moi(); goi("mo", ma="IB2600000005")
        cho("loi", chua="không thấy nút Chào giá")
        dat("gói không có nút Chào giá: báo rõ")

        moi(); goi("mo", ma="IB2699999999")
        cho("loi", chua="Không tìm thấy")
        dat("mã không tồn tại: báo rõ")

        # --- tìm gói ---
        moi(); goi("tim", tu_khoa="trao đổi", khu_vuc="dong nai", gia_tu="200.000.000", gia_den="800.000.000")
        cho("xong", chua="gói khớp")
        ds = [g["ma"] for g in app.STATE["tim"]["ds"]]
        assert app.STATE["tim"]["da_doc"] == len(GOI) and ds == ["IB2600000002", "IB2600000004"], (ds, app.STATE["tim"]["da_doc"])
        dat("tìm qua nhiều trang kết quả, lọc khu vực, giá trị, còn hạn")

        # --- không đọc được dữ liệu tải về, kết quả mở bằng tab mới ---
        TT["cach"] = "chu"
        w.dia_chi.clear()
        (app.HO_SO / "goi_da_mo.json").unlink(missing_ok=True)
        w.viec = dong_het(); time.sleep(2)
        moi(); goi("tim", tu_khoa="IB260000000")
        cho("xong", chua="gói khớp")
        g = {x["ma"]: x for x in app.STATE["tim"]["ds"]}["IB2600000002"]
        assert g["gia"] == 300000000 and g["ten"] == "Mua bộ trao đổi nhiệt dạng tấm" and g["noi"] == "Tỉnh Đồng Nai", g
        moi(); goi("mo", ma="IB2600633120")
        cho("xong", chua="IB2600633120")
        dat("dự phòng: đọc kết quả theo chữ trên trang, đi theo tab mới")

        # --- dừng giữa chừng; bot đang chạy thì từ chối ---
        moi(); goi("mo", ma="IB2600000002"); time.sleep(0.8); goi("huy")
        cho("loi", chua="Đã dừng")
        app.STATE["running"] = True
        assert goi("mo", ma="IB2600633120")["ok"] is False
        app.STATE["running"] = False
        w.rules, truoc = object(), list(w.dia_chi)
        app.STATE["viec"] = None
        w._lam_viec("mo", "IB2600633120")
        assert w.viec is None and "Bot đang chạy" in app.STATE["error"]
        w.rules = None
        app.STATE["error"] = ""
        dat("dừng giữa chừng; bot đang chạy thì không điều hướng")

        if os.environ.get("THU_ANH"):
            TT["cach"] = "json"
            moi(); goi("tim", tu_khoa="trao đổi nhiệt")
            cho("xong", chua="gói khớp")
            from playwright.sync_api import sync_playwright
            app.SETTINGS["setup_done"] = True
            with sync_playwright() as p:
                b = p.chromium.launch(channel="chrome")
                pg = b.new_page(viewport={"width": 1280, "height": 1000}, device_scale_factor=2)
                loi = []
                pg.on("pageerror", lambda e: loi.append(str(e)))
                pg.goto(f"http://127.0.0.1:{ui.server_port}/")
                pg.wait_for_timeout(1500)
                pg.evaluate("document.getElementById('timBox').open = true")
                pg.fill("#timTk", "trao đổi nhiệt")
                pg.locator("#moBox").screenshot(path=os.environ["THU_ANH"] + "/tu_mo_goi.png")
                pg.locator("[data-ma=IB2600633120]").click()
                cho("xong", chua="IB2600633120")
                pg.wait_for_timeout(1500)
                pg.screenshot(path=os.environ["THU_ANH"] + "/mo_xong.png", full_page=True)
                b.close()
                assert not loi, loi
                dat("bấm Mở gói từ danh sách trong giao diện")

    w.q.put(("dong", None))
    time.sleep(2)
    assert not CAM, f"Tool Bid đã bấm nút không được phép: {CAM}"
    dat("không bấm nút gửi giá, Tiếp theo hay Lưu lần nào")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        main(int(sys.argv[1]))
    else:
        ds = [subprocess.Popen([sys.executable, __file__, str(n)]) for n in (1, 2)]
        sys.exit(1 if any([p.wait() for p in ds]) else 0)
