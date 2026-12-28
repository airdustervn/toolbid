"""Thử: đóng cửa sổ Tool Bid là tắt hết (chương trình, node ngầm, Chrome do Tool Bid mở), trên trang giả lập.

  python build/thu_dong_tat_het.py [đường dẫn ToolBid.exe]

Tải lại giao diện thì không tắt. Bot đang chạy: hỏi lại; chọn ở lại thì bot chạy tiếp, đồng ý thì tắt hết.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

import thu_nhieu_goi as T


def cong_mo(cong):
    try:
        T.MO.open(f"http://127.0.0.1:{cong}/json/version", timeout=1).read()
        return True
    except OSError:
        return False


def con_tien_trinh(con_cua=()):
    """Tiến trình còn sống của lần thử này: Chrome dùng hồ sơ thử, và ToolBid.exe/node.exe trong thư mục bản .exe."""
    if os.name == "nt":
        ds = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | ForEach-Object { \"$($_.ProcessId)|$($_.Name)|$($_.ExecutablePath)|$($_.CommandLine)\" }"],
                            capture_output=True, text=True, errors="replace").stdout.splitlines()
        thu_muc = str(Path(sys.argv[1]).resolve().parent).lower() if len(sys.argv) > 1 else "\0"
        return [x[:160] for x in ds if T.DATA.name.lower() in x.lower() or thu_muc in (x.split("|") + ["", "", ""])[2].lower()]
    ds = subprocess.run(["ps", "-eo", "pid,ppid,args"], capture_output=True, text=True).stdout.splitlines()
    return [x[:160] for x in ds if T.DATA.name in x or x.split()[0] in con_cua]


def cac_con(pid):
    if os.name == "nt":
        return ()                              # bản .exe: nhận node.exe theo thư mục cài
    ds = [x.split()[:2] for x in subprocess.run(["ps", "-eo", "pid,ppid"], capture_output=True, text=True).stdout.splitlines()]
    return [a for a, b in ds if b == str(pid)]


def mo():
    lenh = [sys.argv[1]] if len(sys.argv) > 1 else [sys.executable, str(T.GOC / "app" / "toolbid_app.py")]
    p = subprocess.Popen(lenh, env=dict(os.environ, TOOLBID_DEMO="1", TOOLBID_NO_UI="1", TOOLBID_DONG_LA_TAT="1", TOOLBID_PORT=str(T.CONG),
                                        TOOLBID_DATA=str(T.DATA), TOOLBID_URL=T.MOCK + "?dur=900"))
    T.cho("Tool Bid mở", lambda: T.st(T.CONG), 60)
    T.goi(T.CONG, "settings", {"setup_done": True})
    T.goi(T.CONG, "browser/open", {})
    T.cho("cửa sổ", lambda: T.st(T.CONG)["detected"], 40)
    return p


def main():
    rieng = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(170)"])      # tiến trình không liên quan phải còn sống
    for chay in (False, True):
        tb = mo()
        cdp = int((T.DATA / "cdp_port.txt").read_text())
        with sync_playwright() as p:
            b = p.chromium.launch(channel="chrome", headless=True)
            c = b.new_context()
            phu, ui = c.new_page(), c.new_page()              # phu: tab trống để chờ mà vẫn nhận sự kiện hộp thoại
            ui.goto(f"http://127.0.0.1:{T.CONG}/")
            ui.wait_for_selector("#oBar .o")
            ui.mouse.click(5, 300)
            if not chay:
                ui.reload()
                time.sleep(5)
                T.dung("Tải lại giao diện: Tool Bid vẫn chạy", tb.poll() is None and cong_mo(cdp))
            else:
                T.goi(T.CONG, "start", {"ma": T.st(T.CONG)["detected"]["ma"], "gia_san": 200_000_000, "kieu": "phan_ung", "che_do": "de_xuat"})
                ui.wait_for_function("() => document.getElementById('hText').textContent.startsWith('Bot đang')")
                hoi = []
                o_lai = lambda d: (hoi.append(d.type), d.dismiss())
                ui.on("dialog", o_lai)
                ui.close(run_before_unload=True)
                phu.wait_for_timeout(5000)
                T.dung("Bot đang chạy: có hỏi lại, chọn ở lại thì bot chạy tiếp", hoi == ["beforeunload"] and not ui.is_closed() and T.st(T.CONG)["running"], hoi)
                ui.remove_listener("dialog", o_lai)
                ui.on("dialog", lambda d: d.accept())
            node = cac_con(tb.pid)
            ui.close(run_before_unload=True)
            t0 = time.time()
            while time.time() - t0 < 25 and (tb.poll() is None or cong_mo(cdp)):
                phu.wait_for_timeout(300)
            b.close()
        time.sleep(1.5)
        con = con_tien_trinh(node)
        T.dung(f"Đóng cửa sổ khi bot {'đang' if chay else 'không'} chạy: tắt hết sau {time.time() - t0:.0f} giây", tb.poll() is not None and not con, con)
    T.dung("Không đụng tiến trình khác", rieng.poll() is None)
    rieng.kill()
    sys.exit(1 if T.dung.sai else 0)


if __name__ == "__main__":
    main()
