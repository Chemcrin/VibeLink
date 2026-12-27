"""Start the community panel in the selected mode at user login."""
import os
import subprocess
import sys
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parent.parent

if __name__ == "__main__":
    panel = str(ROOT / "pc/main.py").lower()
    for process in psutil.process_iter(["cmdline", "name"]):
        if (process.info["name"] or "").lower() in ("python.exe", "pythonw.exe"):
            if any(arg.lower() == panel for arg in process.info["cmdline"] or []):
                sys.exit(0)
    if "--remote" in sys.argv:
        os.environ["VIBELINK_REMOTE"] = "1"
    subprocess.Popen(
        [sys.executable, "-B", "-X", "utf8", str(ROOT / "pc/launch.py")],
        cwd=str(ROOT), creationflags=subprocess.CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
