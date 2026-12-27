import asyncio as aio
import base64
import ctypes
import hashlib
import io
import ipaddress
import json
import os
import re
import secrets
import socket
import ssl
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))
import providers
import sayhand
import psutil
import win32api
import win32clipboard
import win32con
import win32gui
import win32process
from agents import Agent
from aiohttp import web
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from interaction import answers
from monitor import Feed
from PIL import Image, ImageOps
from transfers import Inbox, frame_jpeg

API, DOWNLOAD = 17662, 17661
APK = HERE.parent / "VibeLink.apk"
STATE = Path(os.environ["LOCALAPPDATA"]) / "VibeLink"
STATE.mkdir(exist_ok=True, parents=True)


def address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("223.5.5.5", 53))
            ip = sock.getsockname()[0]
        except OSError:
            ip = None
    choices = []
    for name, group in psutil.net_if_addrs().items():
        for a in group:
            if a.family != socket.AF_INET:
                continue
            addr = ipaddress.ip_address(a.address)
            if not any(
                addr in ipaddress.ip_network(n) for n in ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12")
            ):
                continue
            network = ipaddress.ip_interface(a.address + "/" + a.netmask).network
            priority = (3 if re.match(r"wlan|wi-fi|无线", name, re.I) else 0) + int(ip == a.address)
            choices.append((priority, a.address, network))
    if not choices:
        raise ValueError("未找到局域网，请连接 Wi-Fi 后重启")
    return max(choices)[1:]


def context(folder):
    pem = folder / "local.pem"
    if not pem.exists():
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "VibeLink")])
        now = datetime.now(timezone.utc)
        crt = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=1825))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("vibelink.local")]), critical=False)
            .sign(key, hashes.SHA256())
        )
        pem.write_bytes(
            crt.public_bytes(serialization.Encoding.PEM)
            + key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
    crt = x509.load_pem_x509_certificate(pem.read_bytes())
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(str(pem))
    return ctx, crt.fingerprint(hashes.SHA256()).hex()


class Speech:
    def __init__(self):
        self.obj = None
        self.status = "准备中"
        self.lock = aio.Lock()

    def load(self):
        import sherpa_onnx as so

        self.obj = so.OfflineRecognizer.from_sense_voice(
            model=str(HERE / "models/model.int8.onnx"),
            tokens=str(HERE / "models/tokens.txt"),
            num_threads=4,
            use_itn=True,
            language="auto",
        )
        self.status = "本机识别"

    def decode(self, pcm, rate=16000):
        import numpy as np

        if not self.obj:
            self.load()
        arr = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        if np.max(np.abs(arr)) < 0.004:
            raise ValueError("声音太轻，请靠近麦克风")
        stream = self.obj.create_stream()
        stream.accept_waveform(rate, arr)
        self.obj.decode_stream(stream)
        value = re.sub(r"<\|[^<>]*?\|>", "", stream.result.text).strip()
        if not value:
            raise ValueError("没听清，请再说一遍")
        return value

    async def warm(self):
        async with self.lock:
            try:
                await aio.to_thread(self.load)
            except Exception:
                self.status = "模型加载失败"


def target():
    h = win32gui.GetForegroundWindow()
    try:
        _, pid = win32process.GetWindowThreadProcessId(h)
        if pid == os.getpid() or win32gui.GetClassName(h) in (
            "Shell_TrayWnd",
            "WorkerW",
            "Progman",
            "Shell_SecondaryTrayWnd",
        ):
            return 0, "请先点电脑输入框"
        return h, psutil.Process(pid).name().removesuffix(".exe")
    except Exception:
        return 0, "等待输入框"


AI_APPS = {
    "chatgpt",
    "codex",
    "deepseek",
    "claude",
    "doubao",
    "yuanbao",
    "workbuddy-app",
    "qwen",
    "kimi",
    "gemini",
    "cherry studio",
}
BROWSERS = {"chrome", "msedge", "firefox", "brave"}


def ai_window(h, app):
    """Bind direct submission to one foreground window and focused child, never a shell."""
    app = app.casefold()
    if not h or app not in AI_APPS | BROWSERS:
        return ""

    class GuiInfo(ctypes.Structure):
        _fields_ = [
            ("size", ctypes.c_uint32),
            ("flags", ctypes.c_uint32),
            ("active", ctypes.c_void_p),
            ("focus", ctypes.c_void_p),
            ("rest", ctypes.c_void_p * 4),
            ("rect", ctypes.c_long * 4),
        ]

    try:
        tid, pid = win32process.GetWindowThreadProcessId(h)
        gui = GuiInfo()
        gui.size = ctypes.sizeof(gui)
        if (
            not ctypes.windll.user32.GetGUIThreadInfo(tid, ctypes.byref(gui))
            or not gui.focus
            or gui.active != h
        ):
            return ""
        title = win32gui.GetWindowText(h)
        if app in BROWSERS and not re.search(
            r"(?i)\b(chatgpt|claude|gemini|deepseek|kimi|qwen|copilot)\b|豆包|通义千问|腾讯元宝", title
        ):
            return ""
        return hashlib.sha256(repr((h, pid, gui.focus, app, title)).encode()).hexdigest()[:32]
    except Exception:
        return ""


def paste(text, image, expected, submit=""):
    h, title = target()
    if not h or (expected and expected != str(h)):
        raise ValueError("电脑焦点变化，请点好输入框再试")

    def modifiers():
        return any(win32api.GetAsyncKeyState(k) & 0x8000 for k in [16, 17, 18, 91, 92, 13])

    if submit and (image or ai_window(h, title) != submit):
        raise ValueError("AI 窗口已切换，未发送。请重新选定输入框")
    if modifiers():
        raise ValueError("请松开电脑组合键再试")
    if image:
        with Image.open(io.BytesIO(base64.b64decode(image))) as pic:
            out = io.BytesIO()
            pic.convert("RGB").save(out, "BMP")
            fmt, data = win32con.CF_DIB, out.getvalue()[14:]
    else:
        fmt, data = win32con.CF_UNICODETEXT, re.sub(r"[\x00-\x1f]+", " ", text).strip()
        if not data:
            raise ValueError("没有可输入的文字")
    try:
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(fmt, data)
        finally:
            win32clipboard.CloseClipboard()
        seq = ctypes.windll.user32.GetClipboardSequenceNumber()
    except Exception:
        raise ValueError("电脑剪贴板忙，请重试")
    if win32gui.GetForegroundWindow() != h or (submit and ai_window(h, title) != submit):
        raise ValueError("焦点已变化，内容留在电脑剪贴板")
    for key, up in [(17, 0), (86, 0), (86, 2), (17, 2)]:
        win32api.keybd_event(key, 0, up, 0)
    if submit:
        time.sleep(0.18)
        if (
            modifiers()
            or win32gui.GetForegroundWindow() != h
            or ai_window(h, title) != submit
            or ctypes.windll.user32.GetClipboardSequenceNumber() != seq
        ):
            raise ValueError("可能已粘贴，焦点或剪贴板变化，未按回车。请在电脑核对")
        win32api.keybd_event(13, 0, 0, 0)
        win32api.keybd_event(13, 0, 2, 0)
    return title


def normalize(image):
    if not image:
        return ""
    try:
        data = base64.b64decode(image, validate=True)
        with Image.open(io.BytesIO(data)) as pic:
            if pic.format != "JPEG" or pic.width * pic.height > 10000000:
                raise ValueError()
            pic = ImageOps.exif_transpose(pic)
            pic.thumbnail((1920, 1920))
            out = io.BytesIO()
            pic.convert("RGB").save(out, "JPEG", quality=90)
            return base64.b64encode(out.getvalue()).decode()
    except Exception:
        raise ValueError("图片无法读取，请重拍")


class Bridge:
    def __init__(self, folder=STATE):
        self.folder = folder
        self.config = folder / "pair.json"
        self.cfg = json.loads(self.config.read_text("utf8")) if self.config.exists() else {}
        self.ctx, self.pin = context(folder)
        self.ip, self.network = address()
        self.pc = "VibeLink"
        self.last = 0
        self.epoch = secrets.token_hex(6)
        self.revision = 0
        self.speech = Speech()
        self.hand = sayhand.SayHand(self.change)
        self.providers_path = folder / "providers.json"
        self.providers = providers.parse(providers.load(self.providers_path))
        self.agents = {k: Agent(k, self.root, self.change, p) for k, p in self.providers.items()}
        self.feed = Feed(self.change)
        self.inbox = Inbox(folder)
        self.runners = []
        self.resetting = False
        self.rotate()
        self.cache = {}
        self.action_lock = aio.Lock()
        self.last_note = "等待手机连接"

    async def update_providers(self, items):
        new = providers.parse(items)
        async with self.action_lock:
            replaced = [a for k, a in self.agents.items() if new.get(k) != a.provider]
            if any(a.job for a in replaced):
                raise ValueError("请先停止该服务正在执行的任务")
            providers.save(self.providers_path, items)
            for a in replaced:
                await a.reset()
            self.agents = {
                k: self.agents[k] if p == self.providers.get(k) else Agent(k, self.root, self.change, p)
                for k, p in new.items()
            }
            self.providers = new
            self.change()

    def root(self):
        p = Path(self.cfg.get("root", str(self.folder / "Projects")))
        if "root" not in self.cfg:
            p.mkdir(exist_ok=True)
        if not p.is_dir():
            raise ValueError("请在电脑端重新选择项目文件夹")
        return p

    def save(self):
        tmp = self.config.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.cfg, ensure_ascii=False), "utf8")
        tmp.replace(self.config)

    def change(self):
        self.revision += 1

    def rotate(self):
        self.key = secrets.token_urlsafe(22)
        self.expiry = time.monotonic() + 300

    def qr(self, ip=None):
        return "|".join(("VL1", ip or self.ip, self.pin, self.key))

    def info(self, rev=""):
        h, title = target()
        v = self.epoch + str(self.revision)
        d = dict(
            pc=self.pc,
            root=self.root().name or "工作目录",
            target=title,
            hwnd=str(h),
            direct=ai_window(h, title),
            browser=title.casefold() in BROWSERS,
            version="1.3.0",
            sayhand=self.hand.state(self.cfg.get("sayhand_enabled", False)),
            elapsed={k: a.progress.snapshot()["elapsed"] for k, a in self.agents.items() if a.job},
            rev=v,
            asr=self.speech.status,
        )
        if rev != v:
            d["providers"] = [p.public() for p in self.providers.values()]
            d["agents"] = {k: a.state() for k, a in self.agents.items()}
            if self.feed.data:
                d["agents"]["pc"] = self.feed.data
        return d

    def check(self, r):
        ip = ipaddress.ip_address(r.remote)
        if not ip.is_loopback and ip not in self.network:
            raise web.HTTPForbidden()
        if "Origin" in r.headers:
            raise web.HTTPForbidden()

    def authorized(self, r):
        d = self.cfg.get("digest")
        return bool(d) and secrets.compare_digest(
            hashlib.sha256(r.headers.get("Authorization", "").encode()).hexdigest(), d
        )

    def protect(self, r):
        if not self.authorized(r):
            raise web.HTTPUnauthorized()
        self.last = time.monotonic()

    async def call(self, r):
        self.check(r)
        try:
            route = r.match_info["name"]
            if route == "pair":
                data = await r.json()
                if (
                    self.resetting
                    or self.cfg.get("digest")
                    or time.monotonic() > self.expiry
                    or not secrets.compare_digest(str(data.get("key", "")).encode(), self.key.encode())
                ):
                    raise ValueError("二维码已失效，请在电脑端重新配对")
                token = secrets.token_urlsafe(32)
                self.cfg.update(
                    digest=hashlib.sha256(("Bearer " + token).encode()).hexdigest(),
                    device=str(data.get("device", "Android"))[:60],
                )
                self.save()
                self.rotate()
                self.last = time.monotonic()
                self.last_note = "已与手机配对"
                return web.json_response(dict(token=token, pc=self.pc))
            self.protect(r)
            if route == "state":
                return web.json_response(self.info(r.query.get("rev", "")))
            if self.resetting:
                raise ValueError("电脑正在切换项目，请稍后再试")
            if route == "upload":
                result = await self.inbox.receive(r, self.protect)
                self.last_note = "收到文件 · " + result["name"]
                return web.json_response(result)
            if route == "frame":
                raw = await r.read()
                jpeg = await aio.to_thread(frame_jpeg, raw) if raw else None
                self.protect(r)
                self.inbox.frame = (time.monotonic(), jpeg) if jpeg else None
                return web.json_response(dict(ok=True))
            if route == "voice":
                pcm = await r.read()
                rate = int(r.query.get("rate", "16000"))
                if rate not in (8000, 16000, 44100, 48000):
                    raise ValueError("不支持的录音采样率")
                if not rate * 2 // 5 <= len(pcm) <= rate * 2 * 46 or len(pcm) % 2:
                    raise ValueError("请按住说话 0.2 到 45 秒")
                async with self.speech.lock:
                    t = await aio.to_thread(self.speech.decode, pcm, rate)
                self.protect(r)
                self.last_note = "已在电脑转写语音"
                return web.json_response(dict(text=t))
            if route != "action":
                raise web.HTTPNotFound()
            data = await r.json()
            async with self.action_lock:
                self.protect(r)
                if self.resetting:
                    raise ValueError("电脑正在关闭或切换项目")
                nonce = str(data.get("nonce", ""))
                if not 12 <= len(nonce) <= 80:
                    raise ValueError("请求编号无效")
                if nonce in self.cache:
                    return web.json_response(self.cache[nonce])
                res = await self.action(data)
                self.cache[nonce] = res
                if len(self.cache) > 100:
                    self.cache.pop(next(iter(self.cache)))
                return web.json_response(res)
        except web.HTTPException:
            raise
        except (ValueError, KeyError, TypeError) as e:
            return web.json_response(dict(error=str(e)[:300]), status=400)
        except Exception:
            return web.json_response(dict(error="电脑端处理失败，请检查连接和文件夹"), status=500)

    async def allow_hand(self, enabled):
        async with self.action_lock:
            if enabled:
                if not self.cfg.get("digest"):
                    raise ValueError("请先配对手机")
                await aio.to_thread(sayhand.check_settings, self.hand.home)
            else:
                await self.hand.close(clear=True)
            self.cfg["sayhand_enabled"] = enabled
            self.save()
            self.change()

    async def action(self, d):
        kind = d.get("to")
        mode = d.get("op")
        text = str(d.get("text", "")).strip()
        if len(text) > 12000:
            raise ValueError("文字不能超过 12000 字")
        if kind == "@sayhand":
            if mode != "stop" and not self.cfg.get("sayhand_enabled"):
                raise ValueError("请先在电脑端部署 SayHand 并允许控制")
            self.last_note = await self.hand.action(d)
            return dict(note=self.last_note, session=self.hand.session)
        if mode == "send":
            img = normalize(d.get("image"))
            refs = d.get("files", [])
            if not (img or text or refs):
                raise ValueError("请先说话、打字或拍照")
            if kind == "pc":
                if refs:
                    raise ValueError("文件已传至电脑收件箱")
                if img and text:
                    raise ValueError("电脑粘贴请分开发送图片与文字")
                if not d.get("hwnd"):
                    raise ValueError("未获取电脑焦点")
                direct = d.get("direct", "")
                if not isinstance(direct, str):
                    raise ValueError("发送目标无效")
                if direct:
                    dest = await aio.to_thread(paste, text, img, d["hwnd"], direct)
                else:
                    dest = paste(text, img, d["hwnd"])
                self.last_note = ("已粘贴并按回车 · " if direct else "已请求粘贴到 ") + dest
                return dict(note=self.last_note)
            if kind not in self.agents:
                raise ValueError("请选择目标")
            extra = self.inbox.attach(refs, self.providers[kind].kind) if refs else ""
            self.agents[kind].send(
                text or ("请分析附件。" if refs else "请分析图片内容。"),
                img,
                d.get("relay") is True,
                extra,
            )
            self.last_note = "任务已发给 " + self.providers[kind].label
            return dict(note="任务已提交")
        if mode == "answer" and kind == "pc":
            feed = self.feed
            q = (feed.data or {}).get("question")
            if not q or q["id"] != d.get("id") or q["id"] in feed.replied or not feed.path:
                raise ValueError("问题已更新，请等手机刷新")
            if feed.path.stat().st_mtime_ns != feed.stamp:
                raise ValueError("会话有新内容，刷新后再答")
            reply = answers(q["items"], d.get("answer"))
            if not d.get("hwnd"):
                raise ValueError("请选中原会话的输入框")
            direct = d.get("direct", "")
            dest = paste(reply, None, d["hwnd"], direct)
            feed.replied.add(q["id"])
            feed.data.update(question=None, status="已转交电脑", pending=0)
            self.change()
            return dict(note=("已粘贴并按回车 · " if direct else "已粘贴，请在电脑提交 · ") + dest)
        agent = self.agents[kind]
        if mode == "answer":
            agent.answer(d["id"], d["answer"])
            return dict(note="已答复")
        if mode in ("stop", "reset"):
            await agent.reset(stop=mode == "stop")
            return dict(note="已停止" if mode == "stop" else "上下文已清空，发送后创建新会话")
        raise ValueError("未知操作")

    async def apk(self, r):
        if ipaddress.ip_address(r.remote) not in self.network and r.remote != "127.0.0.1":
            raise web.HTTPForbidden()
        return web.FileResponse(
            APK,
            headers={
                "Content-Type": "application/vnd.android.package-archive",
                "Content-Disposition": 'attachment; filename="VibeLink.apk"',
                "Cache-Control": "no-store",
            },
        )

    async def clear(self, root=None):
        async with self.action_lock:
            self.resetting = True
            try:
                if root:
                    self.cfg["root"] = root
                else:
                    self.cfg.pop("device", None)
                    self.cfg.pop("digest", None)
                    self.cfg.pop("sayhand_enabled", None)
                    self.last = 0
                    self.rotate()
                await self.hand.close(clear=True)
                self.save()
                self.feed.select(None)
                self.inbox.clear()
                await aio.gather(*(a.reset() for a in self.agents.values()))
                self.cache.clear()
                self.change()
            finally:
                self.resetting = False

    async def start(self):
        app = web.Application(client_max_size=5 * 1024 * 1024)
        app.router.add_post("/{name}", self.call)
        download = web.Application()
        for p in ("/", "/VibeLink.apk"):
            download.router.add_get(p, self.apk)
        for service, port, ctx in ((app, API, self.ctx), (download, DOWNLOAD, None)):
            runner = web.AppRunner(service, access_log=None, shutdown_timeout=3)
            self.runners.append(runner)
            await runner.setup()
            for addr in (self.ip, "127.0.0.1"):
                await web.TCPSite(runner, addr, port, ssl_context=ctx).start()
        self.warming = aio.create_task(self.speech.warm())
        self.following = aio.create_task(self.feed.loop())

    async def close(self):
        self.resetting = True
        await self.hand.close(clear=True)
        if hasattr(self, "following"):
            self.following.cancel()
        for r in self.runners:
            await r.cleanup()
        async with self.action_lock:
            await self.hand.close(clear=True)
        await aio.gather(*(a.reset() for a in self.agents.values()))
