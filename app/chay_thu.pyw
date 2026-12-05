"""Tool Bid – chạy thử trên TRANG GIẢ LẬP (không vào muasamcong thật).

Dùng để làm quen phần mềm hoặc trình diễn cho khách: phiên 5 phút, giá trần 260 triệu,
bước giá 500.000 đ, một đối thủ bot có giá sàn 251 triệu. Dữ liệu lưu riêng ở %APPDATA%\\ToolBid-ChayThu.
"""
import os
import pathlib
import runpy
import sys

here = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(here))
os.environ["TOOLBID_URL"] = (here / "mock_muasamcong.html").as_uri() + \
    "?dur=300&tran=260000000&buoc=500000&san_doi_thu=251000000&nhip=3"
os.environ["TOOLBID_DATA"] = str(pathlib.Path(os.environ.get("APPDATA", pathlib.Path.home())) / "ToolBid-ChayThu")
os.environ["TOOLBID_PORT"] = "8775"
os.environ["TOOLBID_DEMO"] = "1"
runpy.run_path(str(here / "toolbid_app.py"), run_name="__main__")
