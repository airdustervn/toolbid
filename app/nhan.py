"""Nạp lõi engine đã mã hóa bằng khóa lấy từ giấy phép.

Nguyên tắc chống crack:
- app/engine.py (logic chào giá – phần giá trị nhất) KHÔNG đi kèm bản .exe ở dạng rõ.
  Lúc build nó được mã hóa AES-256-GCM thành `engine.enc`.
- Khóa giải mã (EK) chỉ nằm trong token giấy phép hợp lệ do máy chủ ký bằng Ed25519,
  KHÔNG nằm trong file .exe. Máy không có giấy phép thật thì không có EK.
- Vì vậy kẻ crack có vá chỗ kiểm tra bản quyền cũng vô ích: không có EK thì
  không giải mã được engine → không có gì để chạy.

Khi chạy từ mã nguồn (còn engine.py), mọi thứ import bình thường như cũ.
"""
import base64
import json
import os
import sys
import types
from pathlib import Path

AAD = b"toolbid-engine-v1"


def _base():
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def _cac_thu_muc_du_lieu():
    """Các nơi có thể chứa giấy phép đã kích hoạt (kể cả khi đang chạy thử)."""
    ds = []
    env = os.environ.get("TOOLBID_DATA")
    if env:
        ds.append(Path(env))
    ds.append(Path(os.environ.get("APPDATA", Path.home())) / "ToolBid")
    ra, seen = [], set()
    for d in ds:
        s = str(d)
        if s not in seen:
            seen.add(s)
            ra.append(d)
    return ra


def _tu_env():
    s = os.environ.get("TOOLBID_ENGINE_KEY", "")
    if not s:
        return None
    try:
        ek = base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
        return ek if len(ek) == 32 else None
    except Exception:
        return None


def engine_key():
    """Lấy khóa engine (bytes) từ giấy phép hợp lệ trên máy, hoặc None.

    Chỉ dùng cho kiểm thử build: nếu có biến môi trường TOOLBID_ENGINE_KEY thì
    dùng nó (khóa vẫn là bí mật, không nhúng trong .exe; bản phát hành không đặt biến này).
    """
    ek = _tu_env()
    if ek:
        return ek
    try:
        from license import verify_token, machine_id
    except Exception:
        return None
    mid = machine_id()
    for d in _cac_thu_muc_du_lieu():
        try:
            tok = json.loads((d / "ban_quyen.json").read_text(encoding="utf-8")).get("token")
        except Exception:
            continue
        p = verify_token(tok, mid)
        ek = (p or {}).get("ek")
        if ek:
            try:
                return base64.urlsafe_b64decode(ek + "=" * (-len(ek) % 4))
            except Exception:
                pass
    return None


def _giai_ma(blob, ek):
    """blob = nonce(12) + ciphertext||tag ; AES-256-GCM."""
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return AESGCM(ek).decrypt(blob[:12], blob[12:], AAD).decode("utf-8")
    except Exception:
        return None


def nap_engine(ek: bytes = None, force: bool = False):
    """Cài module `engine` vào sys.modules. Trả True nếu nạp được."""
    if not force and "engine" in sys.modules:
        return True
    base = _base()
    enc = base / "engine.enc"
    plain = base / "engine.py"
    if enc.exists():
        if ek is None:
            ek = engine_key()
        if ek is None:
            return False
        src = _giai_ma(enc.read_bytes(), ek)
        if not src:
            return False
        mod = types.ModuleType("engine")
        mod.__file__ = "engine.py"
        sys.modules["engine"] = mod
        exec(compile(src, "engine.py", "exec"), mod.__dict__)
        return True
    if plain.exists():
        return True
    return False
