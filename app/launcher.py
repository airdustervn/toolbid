"""Điểm vào cho bản đóng gói .exe:  ToolBid.exe  hoặc  ToolBid.exe --chay-thu"""
import os
import pathlib
import sys

if "--chay-thu" in sys.argv:
    base = pathlib.Path(getattr(sys, "_MEIPASS", pathlib.Path(__file__).resolve().parent))
    os.environ["TOOLBID_URL"] = (base / "mock_muasamcong.html").as_uri() + \
        "?dur=300&tran=260000000&buoc=500000&san_doi_thu=251000000&nhip=3"
    os.environ["TOOLBID_DATA"] = str(pathlib.Path(os.environ.get("APPDATA", pathlib.Path.home())) / "ToolBid-ChayThu")
    os.environ["TOOLBID_PORT"] = "8775"
    os.environ["TOOLBID_DEMO"] = "1"

import toolbid_app  # noqa: E402

toolbid_app.main()
