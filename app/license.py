"""Bản quyền Tool Bid: kích hoạt với máy chủ, lưu giấy phép có chữ ký Ed25519, kiểm tra offline.

Quy tắc:
- Giấy phép do máy chủ ký; Tool Bid chỉ có khóa CÔNG KHAI nên không tự tạo được giấy phép giả.
- Giấy phép gắn với mã máy; chép sang máy khác sẽ không hợp lệ.
- Cần hỏi lại máy chủ ít nhất 7 ngày một lần (tự làm mỗi ngày khi có mạng).
- Hết hạn / bị khóa chỉ chặn việc BẬT bot mới, không dừng bot đang chạy giữa phiên.
"""
import base64
import hashlib
import json
import os
import platform
import socket
import threading
import time
import urllib.request
from datetime import datetime, timezone

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

API = os.environ.get("TOOLBID_LICENSE_API", "https://vxhxjgiwrjiiexbeobge.supabase.co/functions/v1/license")
PUBLIC_KEY = "VGrbEcyk5pTZXMGvva8VQeuIXsBZrvUoi5rLGhzrQW4"
RECHECK_SECONDS = 24 * 3600


def _b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _parse_time(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def machine_id():
    """Mã máy ổn định, không chứa thông tin cá nhân (băm SHA-256)."""
    raw = ""
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography",
                                0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
                raw = winreg.QueryValueEx(k, "MachineGuid")[0]
        except Exception:
            raw = ""
    if not raw:
        for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            try:
                raw = open(p).read().strip()
                break
            except Exception:
                pass
    if not raw:
        import uuid
        raw = f"{uuid.getnode()}-{platform.node()}"
    return hashlib.sha256(("toolbid:" + raw).encode()).hexdigest()[:32].upper()


def machine_name():
    return (platform.node() or socket.gethostname() or "May tinh")[:60]


def verify_token(token, mid):
    """Trả về payload nếu chữ ký đúng và đúng máy, ngược lại None."""
    try:
        body_b64, sig_b64 = token.split(".")
        body = _b64d(body_b64)
        Ed25519PublicKey.from_public_bytes(_b64d(PUBLIC_KEY)).verify(_b64d(sig_b64), body)
        p = json.loads(body)
        return p if p.get("mid") == mid else None
    except Exception:
        return None


class License:
    def __init__(self, data_dir, version):
        self.path = os.path.join(data_dir, "ban_quyen.json")
        self.version = version
        self.mid = machine_id()
        self.lock = threading.Lock()
        self.token = None
        self.last_error = ""
        self.last_online = 0.0
        try:
            with open(self.path, encoding="utf-8") as f:
                self.token = json.load(f).get("token")
        except Exception:
            pass

    def nap_lai(self):
        """Nhiều phiên Tool Bid dùng chung một giấy phép: đọc lại khi phiên khác vừa đổi tệp."""
        try:
            luc = os.stat(self.path).st_mtime_ns
        except FileNotFoundError:
            luc = 0
        except OSError:
            return
        if luc == getattr(self, "_luc_tep", None):
            return
        try:
            token = None
            if luc:
                with open(self.path, encoding="utf-8") as f:
                    token = json.load(f).get("token")
            self.token, self._luc_tep = token, luc
        except Exception:
            pass

    # ---- máy chủ ----
    def _post(self, action, key):
        body = json.dumps({"action": action, "key": key, "machine_id": self.mid,
                           "machine_name": machine_name(), "app_version": self.version}).encode()
        req = urllib.request.Request(API, body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=12) as r:
            return json.loads(r.read())

    def _save(self, token):
        self.token = token
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"token": token}, f)
        os.replace(tmp, self.path)

    def _clear(self):
        self.token = None
        try:
            os.remove(self.path)
        except FileNotFoundError:
            pass

    def activate(self, key):
        """Kích hoạt mã trên máy này. Trả về (ok, thông báo)."""
        with self.lock:
            try:
                r = self._post("activate", key)
            except Exception:
                return False, "Không kết nối được máy chủ bản quyền. Kiểm tra mạng rồi thử lại."
            if r.get("ok") and verify_token(r.get("token", ""), self.mid):
                self._save(r["token"])
                self.last_online, self.last_error = time.time(), ""
                return True, "Đã kích hoạt bản quyền."
            return False, r.get("message") or "Kích hoạt không thành công."

    def refresh(self):
        """Hỏi lại máy chủ. Mất mạng thì giữ giấy phép cũ (đến hạn 7 ngày)."""
        with self.lock:
            p = self.payload()
            if not p:
                return
            try:
                r = self._post("check", p["key"])
            except Exception:
                self.last_error = "Không kết nối được máy chủ bản quyền"
                return
            self.last_online = time.time()
            if r.get("ok") and verify_token(r.get("token", ""), self.mid):
                self._save(r["token"])
                self.last_error = ""
            elif r.get("reason") in ("locked", "expired", "removed", "not_found"):
                self._clear()
                self.last_error = r.get("message", "")

    def start_background(self, is_busy):
        """Kiểm tra lại mỗi ngày; không đụng tới phiên đang chạy (chỉ ảnh hưởng lần bật bot sau)."""
        def loop():
            time.sleep(5)
            while True:
                p = self.payload()
                if p and (time.time() - self.last_online > RECHECK_SECONDS) and not is_busy():
                    self.refresh()
                time.sleep(600)
        threading.Thread(target=loop, daemon=True).start()

    # ---- trạng thái ----
    def payload(self):
        return verify_token(self.token, self.mid) if self.token else None

    def status(self):
        p = self.payload()
        now = datetime.now(timezone.utc)
        if not p:
            return {"valid": False, "state": "chua_kich_hoat",
                    "message": self.last_error or "Chưa kích hoạt bản quyền."}
        exp, chk = _parse_time(p["exp"]), _parse_time(p["chk"])
        base = {"key": p["key"], "customer": p["customer"], "plan": p.get("plan_name", p["plan"]),
                "max": p["max"], "expires": p["exp"], "check_by": p["chk"]}
        if exp < now:
            return dict(base, valid=False, state="het_han", message="Bản quyền đã hết hạn. Liên hệ nhà cung cấp để gia hạn.")
        if chk < now:
            return dict(base, valid=False, state="can_ket_noi",
                        message="Cần kết nối Internet để xác nhận bản quyền (quá 7 ngày chưa kiểm tra).")
        days = (exp - now).days
        return dict(base, valid=True, state="hop_le", days_left=days,
                    message=f"Bản quyền hợp lệ đến {exp.astimezone().strftime('%d/%m/%Y')}"
                            + (f" (còn {days} ngày)" if days <= 30 else ""))
