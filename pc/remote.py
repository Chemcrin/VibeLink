"""Relay client for a single community panel. Control credentials stay in headers."""
import re
import asyncio
import os
import base64
import sys
import time
from pathlib import Path

import aiohttp

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from bridge import APK, STATE  # noqa: E402

RELAY_HOST = os.getenv("VIBELINK_RELAY_HOST", "").strip()
TOKEN = os.getenv("VIBELINK_TOKEN", "").strip()
if not re.fullmatch(r"[A-Za-z0-9.-]+(:[0-9]{1,5})?", RELAY_HOST):
    raise ValueError("请设置 VIBELINK_RELAY_HOST，只填写中继域名和可选端口")
if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", TOKEN):
    raise ValueError("请使用 README 中的命令生成 VIBELINK_TOKEN")
RELAY_URL = f"https://{RELAY_HOST}"
CONTROL = f"{RELAY_URL}/_vl"
LOG_FILE = STATE / "remote.log"
API_LOCAL = "https://127.0.0.1:17662"


def log(*a):
    line = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a)
    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


async def handle(session, req):
    rid = req.get("id", "")
    method = req.get("method", "POST")
    path = req.get("path", "/")
    headers = dict(req.get("headers") or {})
    x_vl = headers.pop("X-VL-Auth", None)
    if x_vl is not None:
        headers["Authorization"] = x_vl
    else:
        headers.pop("Authorization", None)
    body = base64.b64decode(req.get("body") or "")
    t0 = time.time()
    if method == "GET" and path.split("?")[0] == "/VibeLink.apk":
        if APK.is_file():
            status, ctype, rbody = 200, "application/vnd.android.package-archive", APK.read_bytes()
        else:
            status, ctype, rbody = 404, "text/plain; charset=utf-8", b"APK not found"
    else:
        try:
            async with session.request(
                method, API_LOCAL + path, allow_redirects=False, data=body if body else None, headers=headers, ssl=False,
                timeout=aiohttp.ClientTimeout(total=120, sock_connect=8, sock_read=110),
            ) as r:
                status, ctype, rbody = r.status, r.headers.get("Content-Type", "application/octet-stream"), await r.read()
        except Exception as e:
            status, ctype, rbody = 502, "text/plain; charset=utf-8", b"VibeLink local API not ready"
            log("forward error", type(e).__name__)
    log(method, status, len(rbody), f"{(time.time()-t0)*1000:.0f}ms")
    try:
        async with session.post(
            f"{CONTROL}/reply?id={rid}&status={status}",
            data=rbody, headers={"X-VL-Content-Type": ctype, "X-VL-Control": TOKEN}, allow_redirects=False, timeout=aiohttp.ClientTimeout(total=30),
        ) as r:
            await r.read()
    except Exception as e:
        log("reply error", type(e).__name__)


async def wait_relay(session):
    while True:
        try:
            async with session.get(
                f"{CONTROL}/health", timeout=aiohttp.ClientTimeout(total=12)
            ) as r:
                if r.status == 200:
                    log("relay reachable")
                    return
                log("relay health status", r.status)
        except Exception as e:
            log("relay health error", type(e).__name__)
        await asyncio.sleep(3)


async def main():
    LOG_FILE.write_text("", "utf8")
    log("relay client starting")
    inflight = set()
    async with aiohttp.ClientSession() as session:
        await wait_relay(session)
        fails = 0
        while True:
            try:
                async with session.post(
                    f"{CONTROL}/poll?wait=20", headers={"X-VL-Control": TOKEN}, allow_redirects=False,
                    timeout=aiohttp.ClientTimeout(total=35),
                ) as r:
                    if r.status == 200:
                        req = await r.json()
                        fails = 0
                        t = asyncio.create_task(handle(session, req))
                        inflight.add(t)
                        t.add_done_callback(inflight.discard)
                        continue
                    if r.status == 204:
                        fails = 0
                        continue
                    log("poll status", r.status)
                    fails += 1
            except Exception as e:
                fails += 1
                log("poll error", type(e).__name__)
            await asyncio.sleep(min(3, 1 + fails))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
