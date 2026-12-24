"""Chào nhiều gói thầu cùng lúc, bằng một hoặc nhiều tài khoản muasamcong.

Mỗi gói thầu là một "phiên" = MỘT tiến trình Tool Bid riêng (bot, giá sàn, đồng hồ, nhật ký riêng) nên số của gói này
không thể lẫn sang gói khác, và hai gói đóng cùng một giây không phải chờ nhau. Phiên 0 là Tool Bid bạn mở bằng biểu tượng.
- Mỗi tài khoản có hồ sơ Chrome riêng (cửa sổ, đăng nhập riêng). Các phiên cùng tài khoản dùng chung một cửa sổ Chrome,
  mỗi gói một tab.
- Bản quyền, cài đặt, lịch sử dùng chung; mọi phiên chạy trên cùng một máy nên chỉ tính một máy.

Quy tắc bắt buộc, KHÔNG có tùy chọn tắt: mỗi gói thầu (mã TBMT) chỉ một tài khoản được chào. Hai tài khoản do một người
điều khiển cùng chào một gói có thể bị coi là thông thầu (Điều 16 Luật Đấu thầu 2023).
"""
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

TK_CHINH = "chinh"
SO_PHIEN_TOI_DA = 12
KHONG_RO = "KHONG_RO_MA"


class BiChan(Exception):
    """Không được phép chào gói này. Nội dung hiện thẳng cho người dùng."""


# ---------------- khóa giữa các tiến trình ----------------
class Khoa:
    """Khóa tệp của hệ điều hành: tiến trình tắt hoặc treo máy thì tự nhả, không để lại khóa chết."""

    def __init__(self, path):
        self.path = Path(path)
        self.f = None

    def giu(self, cho=0.0):
        han = time.monotonic() + cho
        while True:
            f = None
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                f = open(self.path, "a+b")
                if os.name == "nt":
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.f = f
                return True
            except OSError:
                if f:
                    f.close()
                if time.monotonic() >= han:
                    return False
                time.sleep(0.03)

    def nha(self):
        if not self.f:
            return
        try:
            if os.name == "nt":
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        self.f.close()
        self.f = None

    def dang_bi_giu(self, cho=0.0):
        """Có tiến trình KHÁC đang giữ khóa này không. cho > 0: hỏi lại trong chừng đó giây, vì một phiên khác cũng đang
        hỏi thì giữ khóa trong chớp mắt."""
        if self.f:
            return False
        if not self.path.exists():
            return False
        if self.giu(cho):
            self.nha()
            return False
        return True

    def __enter__(self):
        if not self.giu(cho=5):
            raise BiChan("Tool Bid đang bận ghi dữ liệu chung. Hãy thử lại.")
        return self

    def __exit__(self, *a):
        self.nha()


def chuan_ma(ma):
    return re.sub(r"[^A-Z0-9]", "", str(ma or "").upper())


class NhieuGoi:
    def __init__(self, goc, phien, tai_khoan, demo=False):
        self.goc = Path(goc)
        self.phien, self.tk, self.demo = int(phien), tai_khoan, demo
        self.dir_khoa = self.goc / "khoa"
        self.khoa_goi = None              # khóa của gói mà bot phiên này đang chạy
        self.ma_giu = None
        self.khoa_mo = {}                 # mã TBMT phiên này đang mở (hoặc đang tự mở) → khóa báo cho tài khoản khác
        self.khoa_chrome = Khoa(self.ho_so(tai_khoan) / f"dung_{self.phien}.lock")
        self._tong = (0.0, None)
        self._khoa_tong = threading.Lock()

    # ---- tệp chung ----
    def _khoa_chung(self):
        return Khoa(self.dir_khoa / "chung.lock")

    def _doc(self, ten, mac_dinh):
        p = self.goc / ten
        for lan in range(5):
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return mac_dinh
            except (OSError, ValueError):       # Windows: tệp đang được thay
                time.sleep(0.02)
        raise BiChan(f"Không đọc được {ten} trong thư mục dữ liệu Tool Bid.")

    def _ghi(self, ten, obj):
        p = self.goc / ten
        tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
        for lan in range(20):
            try:
                os.replace(tmp, p)
                return
            except PermissionError:
                time.sleep(0.02)
        raise BiChan(f"Không ghi được {ten} trong thư mục dữ liệu Tool Bid.")

    def ho_so(self, tk):
        """Thư mục hồ sơ Chrome + phiên đăng nhập của tài khoản. Tài khoản chính giữ chỗ cũ để không phải đăng nhập lại."""
        return self.goc if tk == TK_CHINH else self.goc / "tai_khoan" / tk

    # ---- danh sách tài khoản, phiên ----
    def danh_sach(self):
        d = self._doc("cac_phien.json", {})
        d.setdefault("tai_khoan", [])
        d.setdefault("phien", [])
        if not any(t["id"] == TK_CHINH for t in d["tai_khoan"]):
            d["tai_khoan"].insert(0, {"id": TK_CHINH, "ten": "Tài khoản 1"})
        return d

    def ten_tk(self, tk=None):
        tk = tk or self.tk
        return next((t["ten"] for t in self.danh_sach()["tai_khoan"] if t["id"] == tk), tk)

    def ghi_danh(self, cong):
        """Phiên này báo cổng đang chạy để các phiên khác tìm thấy."""
        with self._khoa_chung():
            d = self.danh_sach()
            d["phien"] = [p for p in d["phien"] if p["id"] != self.phien]
            d["phien"].append({"id": self.phien, "tk": self.tk, "cong": cong})
            d["phien"].sort(key=lambda p: p["id"])
            self._ghi("cac_phien.json", d)

    def them(self, tk, ten, cong_goc):
        """Thêm một phiên. tk rỗng = tài khoản mới tên `ten`. Trả về bản ghi phiên."""
        with self._khoa_chung():
            d = self.danh_sach()
            if len(d["phien"]) >= SO_PHIEN_TOI_DA:
                raise BiChan(f"Tối đa {SO_PHIEN_TOI_DA} gói cùng lúc trên một máy.")
            if tk:
                if not any(t["id"] == tk for t in d["tai_khoan"]):
                    raise BiChan("Không có tài khoản này.")
            else:
                ten = " ".join(str(ten or "").split())[:40]
                if not ten:
                    raise BiChan("Đặt tên cho tài khoản mới (vd tên công ty).")
                if any(t["ten"].lower() == ten.lower() for t in d["tai_khoan"]):
                    raise BiChan("Đã có tài khoản tên này: hãy chọn nó trong danh sách.")
                n = 2
                while any(t["id"] == f"tk{n}" for t in d["tai_khoan"]):
                    n += 1
                tk = f"tk{n}"
                d["tai_khoan"].append({"id": tk, "ten": ten})
            dung = {p["id"] for p in d["phien"]}
            i = next(k for k in range(1, 1000) if k not in dung)
            p = {"id": i, "tk": tk, "cong": cong_goc + i}
            d["phien"].append(p)
            self._ghi("cac_phien.json", d)
        return p

    def doi_ten(self, tk, ten):
        ten = " ".join(str(ten or "").split())[:40]
        with self._khoa_chung():
            d = self.danh_sach()
            if not ten or any(t["ten"].lower() == ten.lower() and t["id"] != tk for t in d["tai_khoan"]):
                raise BiChan("Tên trống hoặc đã dùng cho tài khoản khác.")
            for t in d["tai_khoan"]:
                if t["id"] == tk:
                    t["ten"] = ten
            self._ghi("cac_phien.json", d)

    def bo(self, i):
        with self._khoa_chung():
            d = self.danh_sach()
            d["phien"] = [p for p in d["phien"] if p["id"] != i]
            self._ghi("cac_phien.json", d)

    # ---- gọi các phiên khác ----
    @staticmethod
    def _goi(cong, duong, body=None, cho=1.0):
        req = urllib.request.Request(f"http://127.0.0.1:{cong}/api/{duong}",
                                     None if body is None else json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        mo = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with mo.open(req, timeout=cho) as r:
            return json.loads(r.read())

    def _tom_tat(self, p):
        try:
            t = self._goi(p["cong"], "tom_tat")
            if t.get("phien") == p["id"] and t.get("goc") == str(self.goc):
                return dict(p, song=True, **{k: v for k, v in t.items() if k not in ("phien", "goc")})
        except Exception:
            pass
        return dict(p, song=False)

    def tong_hop(self, moi=False):
        """Tình trạng tất cả các phiên (nhớ 0,8 giây để giao diện hỏi liên tục không tốn máy)."""
        with self._khoa_tong:
            luc, kq = self._tong
            if kq and not moi and time.monotonic() - luc < 0.8:
                return kq
            d = self.danh_sach()
            ten = {t["id"]: t["ten"] for t in d["tai_khoan"]}
            with ThreadPoolExecutor(max(1, len(d["phien"]))) as ex:
                ds = list(ex.map(self._tom_tat, d["phien"]))
            theo_ma = {}
            for p in ds:
                p["ten_tk"] = ten.get(p["tk"], p["tk"])
                if p.get("ma"):
                    theo_ma.setdefault(p["ma"], set()).add(p["tk"])
            for p in ds:                       # hai tài khoản đang mở cùng một gói
                p["trung"] = len(theo_ma.get(p.get("ma"), ())) > 1
            kq = {"phien": ds, "tai_khoan": d["tai_khoan"], "toi": self.phien}
            self._tong = (time.monotonic(), kq)
            return kq

    def lenh(self, p, duong, body=None):
        return self._goi(p["cong"], duong, body or {}, cho=3)

    def mo_phien(self, p, them_env=None):
        """Bật tiến trình của phiên và chờ nó trả lời. Trả về bản ghi có cổng đang dùng."""
        t = self._tom_tat(p)
        if t["song"]:
            return t
        env = dict(os.environ, TOOLBID_DATA=str(self.goc), TOOLBID_PHIEN=str(p["id"]), TOOLBID_TK=p["tk"],
                   TOOLBID_PORT=str(p["cong"]), TOOLBID_NO_UI="1",
                   PYINSTALLER_RESET_ENVIRONMENT="1", **(them_env or {}))   # bản .exe: chạy như một bản độc lập
        lenh = [sys.executable] if getattr(sys, "frozen", False) else \
            [sys.executable, str(Path(__file__).resolve().parent / "toolbid_app.py")]
        co = {"creationflags": 0x00000008 | 0x00000200} if os.name == "nt" else {"start_new_session": True}
        subprocess.Popen(lenh, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, close_fds=True, **co)
        han = time.monotonic() + 45
        while time.monotonic() < han:
            time.sleep(0.25)
            q = next((x for x in self.danh_sach()["phien"] if x["id"] == p["id"]), p)   # cổng có thể đã đổi
            t = self._tom_tat(q)
            if t["song"]:
                return t
        raise BiChan("Không mở được phiên cho gói này. Hãy thử lại.")

    # ---- Chrome dùng chung giữa các phiên cùng tài khoản ----
    def _phien_khac_dung_chrome(self):
        for f in self.ho_so(self.tk).glob("dung_*.lock"):
            m = re.fullmatch(r"dung_(\d+)", f.stem)
            if m and int(m.group(1)) != self.phien and Khoa(f).dang_bi_giu():
                yield int(m.group(1))

    def chrome_con_nguoi_dung(self):
        return any(True for _ in self._phien_khac_dung_chrome())

    def la_phien_dau(self):
        """Việc chung cho cả cửa sổ (bấm Đồng ý, lưu đăng nhập) chỉ một phiên làm, tránh bấm hai lần."""
        return all(i > self.phien for i in self._phien_khac_dung_chrome())

    # ---- mỗi gói chỉ một tài khoản ----
    def _loi_tai_khoan(self, ma, chu):
        return BiChan(f"Gói {ma} đã do {self.ten_tk(chu)} chào. Hai tài khoản không được chào cùng một gói "
                      "(rủi ro thông thầu), Tool Bid không chạy.")

    def _loi_mo(self, ma, tk):
        """Vì sao tài khoản tk không được mở gói ('' nếu được)."""
        khac = lambda t, viec: (f"Gói {ma} {viec} {self.ten_tk(t)}. Hai tài khoản không được vào cùng một gói (rủi ro "
                                "thông thầu), Tool Bid không mở.")
        c = self._doc("goi_tai_khoan.json", {}).get(ma)
        dang = Khoa(self.dir_khoa / f"goi_{ma}.lock").dang_bi_giu(cho=0.15)
        if c and c["tk"] != tk and (c.get("da_chao") or dang):
            return khac(c["tk"], "đã do" if c.get("da_chao") else "đang có bot chạy ở") + \
                ("" if c.get("da_chao") else " Muốn đổi tài khoản thì dừng bot đó trước.")
        if dang and ma != self.ma_giu:
            return f"Gói {ma} đang có bot chạy ở một phiên khác: xem gói đó trên thanh theo dõi."
        for f in self.dir_khoa.glob(f"mo_{ma}_*.lock"):
            m = re.fullmatch(rf"mo_{ma}_(\w+)_(\d+)", f.stem)
            if m and m.group(1) != tk and Khoa(f).dang_bi_giu(cho=0.15):
                return khac(m.group(1), "đang mở ở") + " Muốn đổi tài khoản thì đóng tab gói đó ở tài khoản kia trước."
        return ""

    def duoc_mo(self, ma, tk=None):
        """Chặn ngay từ bước mở gói: báo BiChan nếu tài khoản khác đã chào, đang chạy bot hoặc đang mở gói này.
        tk: tài khoản sẽ mở ('' = tài khoản mới sắp tạo); bỏ trống = tài khoản của phiên này."""
        loi = self._loi_mo(chuan_ma(ma), self.tk if tk is None else tk)
        if loi:
            raise BiChan(loi)

    def danh_dau_mo(self, ds, them=None):
        """Báo cho các phiên khác: phiên này đang mở các gói `ds`. `them`: gói sắp tự mở, chỉ nhận nếu không bị chặn
        (kiểm tra và nhận trong một lần khóa, nên hai tài khoản bấm cùng lúc thì chỉ một bên được)."""
        ds = {chuan_ma(m) for m in ds} - {""}
        if them:
            with self._khoa_chung():
                self.duoc_mo(them)
                self._giu_mo(chuan_ma(them))
            ds.add(chuan_ma(them))
        for m in ds - set(self.khoa_mo):
            self._giu_mo(m)
        for m in set(self.khoa_mo) - ds:
            self.khoa_mo.pop(m).nha()

    def _giu_mo(self, ma):
        if ma not in self.khoa_mo:
            k = Khoa(self.dir_khoa / f"mo_{ma}_{self.tk}_{self.phien}.lock")
            if k.giu(cho=0.3):
                self.khoa_mo[ma] = k

    def giu_goi(self, ma):
        """Giành quyền chạy bot cho gói. Báo BiChan nếu tài khoản khác đã chào hoặc phiên khác đang chạy gói này."""
        ma = chuan_ma(ma)
        with self._khoa_chung():
            dang = [f.stem[4:] for f in self.dir_khoa.glob("goi_*.lock") if Khoa(f).dang_bi_giu(cho=0.1)]
            if not ma and dang:
                raise BiChan("Không đọc được mã TBMT trên tab Chào giá, trong khi một gói khác đang chạy: không kiểm tra "
                             "được hai gói có trùng nhau không, nên bot không chạy.")
            if KHONG_RO in dang:
                raise BiChan("Đang có bot chạy một gói không đọc được mã TBMT: không kiểm tra được trùng gói, nên không "
                             "bật thêm bot. Hãy chờ phiên đó xong hoặc dừng nó.")
            if ma:
                chu = self._doc("goi_tai_khoan.json", {})
                c = chu.get(ma)
                if ma in dang:
                    if c and c["tk"] != self.tk:
                        raise self._loi_tai_khoan(ma, c["tk"])
                    raise BiChan(f"Gói {ma} đang có bot chạy ở một phiên khác.")
                if c and c["tk"] != self.tk and c.get("da_chao"):
                    raise self._loi_tai_khoan(ma, c["tk"])
            k = Khoa(self.dir_khoa / f"goi_{ma or KHONG_RO}.lock")
            if not k.giu(cho=0.5):
                raise BiChan(f"Gói {ma or 'này'} đang có bot chạy ở một phiên khác.")
            if ma:
                try:
                    chu[ma] = {"tk": self.tk, "da_chao": bool(c and c["tk"] == self.tk and c.get("da_chao")),
                               "luc": datetime.now().isoformat(timespec="seconds")}
                    self._ghi("goi_tai_khoan.json", chu)
                except Exception:
                    k.nha()
                    raise
            self.khoa_goi, self.ma_giu = k, ma

    def da_chao(self, ma):
        """Tài khoản này đã có giá chào ở gói `ma` (bot hoặc người chào): từ đây tài khoản khác không được chào gói đó.
        Trả về tên tài khoản khác nếu gói đã thuộc về tài khoản đó."""
        ma = chuan_ma(ma)
        if not ma:
            return None
        with self._khoa_chung():
            chu = self._doc("goi_tai_khoan.json", {})
            c = chu.get(ma)
            if c and c["tk"] != self.tk and (c.get("da_chao") or Khoa(self.dir_khoa / f"goi_{ma}.lock").dang_bi_giu()):
                return self.ten_tk(c["tk"])
            if not (c and c["tk"] == self.tk and c.get("da_chao")):
                chu[ma] = {"tk": self.tk, "da_chao": True, "luc": datetime.now().isoformat(timespec="seconds")}
                self._ghi("goi_tai_khoan.json", chu)
        return None

    def nha_goi(self):
        """Bot dừng: nhả khóa. Gói chưa có giá chào nào thì trả lại, tài khoản khác vẫn chạy được."""
        if not self.khoa_goi:
            return
        try:
            with self._khoa_chung():
                chu = self._doc("goi_tai_khoan.json", {})
                c = chu.get(self.ma_giu)
                if c and c["tk"] == self.tk and not c.get("da_chao"):
                    del chu[self.ma_giu]
                    self._ghi("goi_tai_khoan.json", chu)
        except Exception:
            pass
        finally:
            self.khoa_goi.nha()
            self.khoa_goi, self.ma_giu = None, None

    def goi_phien_khac_dang_chay(self):
        """Mã các gói đang có bot chạy ở phiên khác CÙNG tài khoản: tab của chúng nằm chung cửa sổ, phiên này phải bỏ qua."""
        dang = {f.stem[4:] for f in self.dir_khoa.glob("goi_*.lock")
                if f.stem[4:] != (self.ma_giu or "") and Khoa(f).dang_bi_giu()}
        if not dang:
            return dang
        chu = self._doc("goi_tai_khoan.json", {})
        return {m for m in dang if (chu.get(m) or {}).get("tk") == self.tk}

    # ---- giá sàn, giảm giá người dùng nhập cho từng gói ----
    def goi_luu(self):
        return self._doc("goi_da_luu.json", {})

    def luu_goi(self, ma, g):
        """Ghi một gói. Bản cũ hơn bản đang có thì bỏ (các lần gõ liên tiếp có thể tới không theo thứ tự)."""
        with self._khoa_chung():
            d = self.goi_luu()
            if str((d.get(ma) or {}).get("luc") or "") > str(g.get("luc") or ""):
                return
            d[ma] = g
            while len(d) > 500:
                del d[min(d, key=lambda k: str(d[k].get("luc") or ""))]
            self._ghi("goi_da_luu.json", d)

    # ---- địa chỉ gói đã mở: riêng từng tài khoản (phiên chào giá là của tài khoản đó), chung cho các phiên cùng tài khoản ----
    def doc_dia_chi(self):
        try:
            return json.loads((self.ho_so(self.tk) / "goi_da_mo.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def ghi_dia_chi(self, cua_minh):
        """Ghép phần phiên này vừa biết vào tệp, không xóa phần phiên khác ghi. Trả về bảng đầy đủ."""
        with self._khoa_chung():
            d = self.doc_dia_chi()
            for ma, dc in cua_minh.items():
                d[ma] = dict(d.pop(ma, {}), **dc)
            while len(d) > 300:
                d.pop(next(iter(d)))
            self._ghi(str((self.ho_so(self.tk) / "goi_da_mo.json").relative_to(self.goc)), d)
        return d

    # ---- lịch sử chung ----
    def ghi_lich_su(self, kq):
        with self._khoa_chung():
            h = self._doc("lich_su.json", [])
            h.insert(0, kq)
            self._ghi("lich_su.json", h[:500])

