"""Mã hóa app/engine.py thành engine.enc bằng AES-256-GCM lúc build.

Khóa EK lấy từ biến môi trường ENGINE_KEY (base64url của 32 byte).
Chạy:  python build/ma_hoa_engine.py <nguon engine.py> <dich engine.enc>
Phải khớp với app/nhan.py (AAD, bố cục nonce+ciphertext).
"""
import base64
import os
import sys

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

AAD = b"toolbid-engine-v1"


def _key():
    s = os.environ.get("ENGINE_KEY", "")
    if not s:
        raise SystemExit("Thiếu biến môi trường ENGINE_KEY.")
    ek = base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    if len(ek) != 32:
        raise SystemExit(f"ENGINE_KEY phải là 32 byte (hiện {len(ek)}).")
    return ek


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else "app/engine.py"
    dst = sys.argv[2] if len(sys.argv) > 2 else "engine.enc"
    data = open(src, "rb").read()
    nonce = os.urandom(12)
    ct = AESGCM(_key()).encrypt(nonce, data, AAD)
    open(dst, "wb").write(nonce + ct)
    print(f"Da ma hoa {src} -> {dst} ({len(nonce + ct)} byte)")


if __name__ == "__main__":
    main()
