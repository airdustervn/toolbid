"""Đồng bộ đồng hồ với máy chủ muasamcong để chốt giá chính xác tới phần 0,x giây.

Máy chủ trả header `Date` (chỉ chính xác tới GIÂY). Mỗi lần hỏi ta biết:
    giờ máy chủ lúc nhận yêu cầu ∈ [Date, Date + 1)   và   lúc đó nằm giữa [lúc gửi, lúc nhận] của máy mình.
=> độ lệch  lech = giờ_máy_chủ − giờ_máy_mình  ∈ [Date − lúc_nhận, Date + 1 − lúc_gửi].
Giao (intersect) nhiều lần hỏi được một khoảng hẹp dần. Để hẹp nhanh, mỗi lần hỏi được canh giờ sao cho
yêu cầu tới máy chủ đúng lúc máy chủ "nhảy giây" theo ước lượng hiện tại (chia đôi khoảng) – sau 8–10 lần
sai số còn khoảng nửa thời gian khứ hồi (RTT), thường 10–40 ms ở Việt Nam.

Mọi mốc thời gian ở đây tính theo time.monotonic() (không bị ảnh hưởng khi Windows chỉnh giờ hệ thống):
    giờ_máy_chủ (epoch giây) = time.monotonic() + lech
"""
import http.client
import math
import ssl
import threading
import time
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime

CUA_SO_GIAY = 300          # chỉ dùng mẫu trong 5 phút gần nhất (đồng hồ máy trôi vài chục ppm)


def _ssl_ctx():
    """muasamcong.mof.gov.vn dùng khóa DH quá ngắn, OpenSSL 3 từ chối (DH_KEY_TOO_SMALL).
    Chỉ dùng bộ mã ECDHE (máy chủ có hỗ trợ) để tránh DH mà vẫn giữ kiểm tra chứng chỉ."""
    ctx = ssl.create_default_context()
    try:
        ctx.set_ciphers("ECDHE+AESGCM:ECDHE+CHACHA20:ECDHE:!aNULL:!MD5")
    except ssl.SSLError:
        pass
    return ctx


class DongHoMayChu:
    def __init__(self, url, timeout=4.0):
        u = urllib.parse.urlsplit(url)
        self.https = u.scheme == "https"
        self.host = u.hostname
        self.port = u.port
        self.path = "/"
        self.timeout = timeout
        self.mau = []              # (lúc_gửi_mono, lúc_nhận_mono, Date_epoch)
        self.rtt_min = None
        self.loi = ""
        self._conn = None
        self._lock = threading.Lock()
        self._dung = threading.Event()
        self._yeu_cau = threading.Event()
        self._luong = None

    # ---------- hỏi giờ ----------
    def _ket_noi(self):
        if self._conn is None:
            if self.https:
                self._conn = http.client.HTTPSConnection(self.host, self.port, timeout=self.timeout,
                                                         context=_ssl_ctx())
            else:
                self._conn = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
            self._conn.connect()
        return self._conn

    def _hoi_mot_lan(self):
        """Gửi 1 yêu cầu HEAD, trả về (gửi, nhận, Date) theo monotonic, hoặc None."""
        for lan in range(2):
            try:
                c = self._ket_noi()
                t0 = time.monotonic()
                c.request("HEAD", self.path, headers={"Cache-Control": "no-cache", "Connection": "keep-alive"})
                r = c.getresponse()
                t1 = time.monotonic()
                r.read()
                d = r.getheader("Date")
                if r.getheader("Connection", "").lower() == "close":
                    self._dong_kn()
                if not d:
                    self.loi = "Máy chủ không trả giờ (thiếu header Date)"
                    return None
                return t0, t1, parsedate_to_datetime(d).timestamp()
            except Exception as e:
                self._dong_kn()
                self.loi = str(e).splitlines()[0][:120] if str(e) else type(e).__name__
                if lan == 0:
                    continue
        # máy dùng proxy hệ thống: thử urllib (không giữ kết nối)
        try:
            sch = "https" if self.https else "http"
            req = urllib.request.Request(f"{sch}://{self.host}{':' + str(self.port) if self.port else ''}/",
                                         method="HEAD")
            t0 = time.monotonic()
            with urllib.request.urlopen(req, timeout=self.timeout, context=_ssl_ctx() if self.https else None) as r:
                t1 = time.monotonic()
                d = r.headers.get("Date")
            if d:
                return t0, t1, parsedate_to_datetime(d).timestamp()
        except Exception as e:
            self.loi = str(e).splitlines()[0][:120]
        return None

    def _dong_kn(self):
        try:
            if self._conn:
                self._conn.close()
        except Exception:
            pass
        self._conn = None

    # ---------- tính độ lệch ----------
    @staticmethod
    def _giao(mau):
        lo, hi = -math.inf, math.inf
        for t0, t1, d in mau:
            lo, hi = max(lo, d - t1), min(hi, d + 1 - t0)
        return lo, hi

    def _khoang(self):
        """(lo, hi) của độ lệch từ các mẫu còn hiệu lực; bỏ mẫu cũ nếu mâu thuẫn (máy chủ đổi giờ / nhiều máy chủ)."""
        now = time.monotonic()
        with self._lock:
            self.mau = [m for m in self.mau if now - m[1] <= CUA_SO_GIAY]
            mau = list(self.mau)
        while mau:
            lo, hi = self._giao(mau)
            if lo <= hi:
                return lo, hi
            mau.pop(0)
        return None

    def them_mau(self, t0, t1, d):
        with self._lock:
            self.mau.append((t0, t1, d))
            rtt = t1 - t0
            self.rtt_min = rtt if self.rtt_min is None else min(self.rtt_min, rtt)

    def lech(self):
        """Độ lệch giữa giờ máy chủ (epoch) và time.monotonic(); None nếu chưa đồng bộ."""
        k = self._khoang()
        return None if k is None else (k[0] + k[1]) / 2

    def sai_so(self):
        """Nửa độ rộng khoảng tin cậy (giây); None nếu chưa đồng bộ."""
        k = self._khoang()
        return None if k is None else (k[1] - k[0]) / 2

    def mot_chieu(self):
        """Ước lượng thời gian gói tin đi từ máy mình tới máy chủ (≈ RTT nhỏ nhất / 2)."""
        return (self.rtt_min or 0.1) / 2

    def dao_dong(self):
        """Mạng chập chờn tới mức nào: thời gian khứ hồi ở mức chậm (9/10 số lần) trừ mức nhanh nhất, giây."""
        with self._lock:
            r = sorted(t1 - t0 for t0, t1, _ in self.mau)
        return r[min(len(r) - 1, int(len(r) * 0.9))] - r[0] if len(r) >= 5 else 0.0

    def gio_may_chu(self):
        l = self.lech()
        return None if l is None else time.monotonic() + l

    def da_dong_bo(self, can=0.25):
        s = self.sai_so()
        return s is not None and s <= can

    # ---------- lịch hỏi ----------
    def dong_bo(self, so_lan=10, het_gio=None):
        """Hỏi giờ so_lan lần, mỗi lần canh để yêu cầu tới máy chủ đúng lúc máy chủ nhảy giây (chia đôi)."""
        lan = 0
        while lan < so_lan and not self._dung.is_set():
            if het_gio and time.monotonic() > het_gio:
                break
            k = self._khoang()
            if k is not None and self.rtt_min is not None:
                giua = (k[0] + k[1]) / 2
                # muốn: lúc_gửi + RTT/2 + giua ≡ 0 (mod 1)  → gửi đúng lúc máy chủ nhảy giây
                now = time.monotonic()
                toi = now + self.rtt_min / 2 + giua
                cho = (math.ceil(toi) - toi) + 0.05 * (lan % 2)   # lệch nhẹ xen kẽ để không kẹt ở biên
                if cho < 0.15:
                    cho += 1.0
                time.sleep(cho)
            m = self._hoi_mot_lan()
            if m:
                self.them_mau(*m)
                lan += 1
            else:
                time.sleep(1.0)
                lan += 1
        return self.lech() is not None

    def chay_nen(self, chu_ky=20.0):
        """Luồng nền: đồng bộ lúc đầu, sau đó mỗi chu_ky giây hỏi thêm 1–2 lần; dong_bo_lai() để hỏi dồn."""
        def _run():
            self.dong_bo(10)
            while not self._dung.is_set():
                if self._yeu_cau.wait(chu_ky):
                    self._yeu_cau.clear()
                    if not self._dung.is_set():
                        self.dong_bo(8)
                elif not self._dung.is_set():
                    self.dong_bo(2)
            self._dong_kn()
        self._luong = threading.Thread(target=_run, daemon=True)
        self._luong.start()
        return self

    def dong_bo_lai(self):
        self._yeu_cau.set()

    def dung(self):
        self._dung.set()
        self._yeu_cau.set()

    def mo_ta(self):
        s, l = self.sai_so(), self.lech()
        if s is None:
            return "chưa đồng bộ được giờ máy chủ" + (f" ({self.loi})" if self.loi else "")
        lech_may = l - (time.time() - time.monotonic())
        return (f"giờ máy {'chậm' if lech_may > 0 else 'nhanh'} hơn máy chủ {abs(lech_may):.2f} giây "
                f"(sai số ±{s * 1000:.0f} ms, mạng 1 chiều ~{self.mot_chieu() * 1000:.0f} ms)")
