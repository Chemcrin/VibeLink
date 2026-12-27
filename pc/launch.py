"""Start the Tk control panel without leaving a terminal on the desktop."""

import ctypes
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here / "lib"))
check = [
    "numpy",
    "psutil",
    "win32clipboard",
    "win32gui",
    "aiohttp",
    "cryptography",
    "PIL",
    "sherpa_onnx",
    "qrcode",
    "zstandard",
]
missing = [name for name in check if not importlib.util.find_spec(name)]
if missing or sys.version_info[:2] != (3, 11):
    ctypes.windll.user32.MessageBoxW(
        0, "请使用 Python 3.11 x64 并按照使用说明安装依赖。\n缺少 " + ", ".join(missing), "声桥", 16
    )
    sys.exit(1)
folder = Path(os.environ["LOCALAPPDATA"]) / "VibeLinkCommunity"
folder.mkdir(exist_ok=True)
with (folder / "launcher.log").open("wb") as log:
    subprocess.Popen(
        [sys.executable, "-B", "-X", "utf8", str(here / "main.py")],
        cwd=here,
        creationflags=subprocess.CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=log,
    )
