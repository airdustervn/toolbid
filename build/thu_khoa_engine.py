"""Kiểm tra: engine đã mã hóa -> không có khóa thì KHÔNG nạp được, có khóa thì nạp được.
Chạy từ mã nguồn trong CI, không đụng tới app/engine.py gốc."""
import base64
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    d = tempfile.mkdtemp(prefix="thu_khoa_")
    for f in ("engine.py", "nhan.py", "license.py"):
        shutil.copy(os.path.join(ROOT, "app", f), d)
    shutil.copy(os.path.join(ROOT, "build", "ma_hoa_engine.py"), d)
    key = base64.urlsafe_b64encode(os.urandom(32)).decode()
    env = dict(os.environ, ENGINE_KEY=key)
    subprocess.run([sys.executable, "ma_hoa_engine.py", "engine.py", "engine.enc"],
                   cwd=d, env=env, check=True)
    os.remove(os.path.join(d, "engine.py"))   # giống bản .exe: không còn engine.py rõ

    code = (
        "import sys; sys.path.insert(0,'.')\n"
        "import nhan\n"
        "assert nhan.nap_engine() is False, 'khong co khoa ma van nap duoc engine!'\n"
        "import base64, os\n"
        "ek = base64.urlsafe_b64decode(os.environ['K']+'==')\n"
        "assert nhan.nap_engine(ek, force=True) is True, 'co khoa ma khong nap duoc'\n"
        "import engine\n"
        "assert all(hasattr(engine,s) for s in ['Rules','Snapshot','State','quyet_dinh','gia_theo_buoc','con_dung'])\n"
        "print('OK: engine chi nap duoc khi co khoa giay phep')\n"
    )
    env2 = {k: v for k, v in os.environ.items() if k != "TOOLBID_ENGINE_KEY"}
    env2["K"] = key
    r = subprocess.run([sys.executable, "-I", "-c", code], cwd=d, env=env2)
    shutil.rmtree(d, ignore_errors=True)
    if r.returncode != 0:
        raise SystemExit("THU KHOA ENGINE THAT BAI")


if __name__ == "__main__":
    main()
