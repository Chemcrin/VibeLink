"""Local SayHand subprocess adapter, adapted from the VibeLink community branch (9d1c2ae)."""

import asyncio
import json
import re
import secrets
import subprocess
import time
import tomllib

import psutil

import setup_sayhand as setup

ACTIONS = {
    "click": "点击", "double_click": "双击", "right_click": "右击", "move": "移动光标",
    "drag": "拖动", "scroll": "滚动", "type_text": "输入文字", "open_app": "打开应用",
    "hotkey": "使用快捷键", "pause": "等待", "wait": "等待画面变化", "reply": "回复",
    "look_closer": "放大查看", "look_back": "查看之前画面", "switch_display": "切换屏幕",
    "ask_confirm": "请求确认", "draw": "标注画面",
}
SETUP_HINT = "请在电脑端点「配置」，设置模型账号并从托盘退出 SayHand"


def check_settings(home):
    setup.verify(home)
    try:
        cfg = tomllib.loads((home / "settings.toml").read_text("utf-8-sig"))
        name = cfg.get("model", {}).get("provider", "openai")
        live = cfg.get("provider", {}).get(name, {}).get("live", "")
        ask = cfg.get("session", {}).get("ask_first", True)
        directory = cfg.get("log", {}).get("dir", "logs")
    except (OSError, ValueError, TypeError, AttributeError) as e:
        raise ValueError(SETUP_HINT) from e
    if live or ask is not True or directory != "logs":
        raise ValueError("请使用按键说话模式，开启重要操作确认，并保留默认 logs 目录")
    if any((p.info["name"] or "").lower() == "sayhand.exe"
           for p in psutil.process_iter(["name"])):
        raise ValueError("请从电脑右下角托盘退出独立运行的 SayHand")


class SayHand:
    def __init__(self, change, home=setup.HOME):
        self.home = home
        self.change = change
        self.proc = self.reader = self.watcher = None
        self.session = self.confirmation = ""
        self.paused = False
        self.log = []
        self.prompt = ""
        self.status = "等待指令"
        self.last_poll = 0
        self.ready = asyncio.Event()

    def state(self, allowed):
        self.last_poll = time.monotonic()
        installed = setup.installed(self.home)
        status = self.status
        if not installed:
            status = "请在电脑端点「部署 SayHand」"
        elif not allowed:
            status = "请在电脑端点「允许控制」"
        return dict(installed=installed, allowed=installed and allowed, status=status,
                    session=self.session, paused=self.paused, confirmation=self.confirmation,
                    prompt=self.prompt if self.confirmation else "",
                    log=list(self.log))

    def note(self, text, kind="step"):
        self.log.append(dict(type=kind, text=text[:2000]))
        self.log = self.log[-32:]
        self.change()

    async def output(self, proc):
        # Forward replies only. Diagnostics can contain paths or account details.
        async for raw in proc.stdout:
            if proc is not self.proc:
                return
            line = raw.decode("utf8", "replace").strip()
            if line.startswith("→ 回复："):
                self.note(line.removeprefix("→ 回复："), "ai")
            elif line.startswith("需要确认："):
                self.prompt = line[:1000]
                self.note(self.prompt, "ai")

    def event(self, row):
        ev = row.get("ev")
        if ev == "session_open":
            self.status = "已就绪"
            self.ready.set()
        elif ev == "ask":
            self.status = "正在查看屏幕"
        elif ev == "step":
            action = row.get("action", "")
            if isinstance(action, dict):
                action = action.get("name", "")
            label = ACTIONS.get(str(action).partition("(")[0], "分析画面")
            self.status = label
            self.note(label + ("" if str(row.get("result")).startswith("Done") else "（未完成）"))
        elif ev == "confirm_asked":
            self.confirmation = secrets.token_hex(12)
            self.status = "请核对操作并手动确认"
        elif ev == "confirm_answer":
            self.confirmation = self.prompt = ""
            self.status = "已收到确认回复"
        elif ev == "takeover":
            self.paused = True
            self.status = "人工接管，任务已暂停"
        elif ev == "resume":
            self.paused = False
            self.status = "已继续"
        elif ev == "task_end":
            self.paused = False
            self.confirmation = self.prompt = ""
            self.status = "已完成" if row.get("why") == "完成" else "任务已结束"
            self.note(f"{self.status} · {row.get('steps', 0)} 步")
        elif ev == "ask_failed":
            self.status = "模型请求失败，请检查账号、额度和网络"
            self.note(self.status, "error")
        else:
            return
        self.change()

    async def watch(self, proc):
        # Only tail the new process's JSONL, including rotated parts. Do not forward raw logs.
        path = None
        offset = 0
        part = 1
        reason = "SayHand 已退出，" + SETUP_HINT
        try:
            while proc is self.proc and proc.returncode is None:
                if time.monotonic() - self.last_poll > 60:
                    reason = "手机离线超过 60 秒，已停止控制"
                    break
                if path is None:
                    candidates = (self.home / "logs").glob(f"run-*-{proc.pid}.jsonl")
                    path = max((p for p in candidates if p.stat().st_mtime >= self.started_at),
                               key=lambda p: p.name, default=None)
                    if path:
                        stem = path.stem
                if path:
                    with path.open("rb") as f:
                        f.seek(offset)
                        for _ in range(128):
                            line = f.readline(1048576)
                            if not line.endswith(b"\n"):
                                break
                            offset = f.tell()
                            row = json.loads(line)
                            if row.get("ev") == "session_closed":
                                reason = "会话已结束"
                                return
                            self.event(row)
                        else:
                            await asyncio.sleep(0)
                            continue
                    following = path.with_name(f"{stem}.{part+1}.jsonl")
                    if following.exists():
                        part += 1
                        path, offset = following, 0
                await asyncio.sleep(0.15)
        except (ValueError, OSError, AttributeError):
            reason = "无法读取 SayHand 进度，已停止控制"
        finally:
            if self.proc is proc:
                await self.close(reason)

    async def start(self):
        await asyncio.to_thread(check_settings, self.home)
        self.ready.clear()
        self.started_at = time.time() - 2
        self.last_poll = time.monotonic()
        self.status = "正在启动"
        self.change()
        try:
            self.proc = await asyncio.create_subprocess_exec(
                str(self.home / "sayhand.exe"), "run", "--start", "--execute",
                cwd=str(self.home), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
                limit=1024 * 1024,
            )
            self.reader = asyncio.create_task(self.output(self.proc))
            self.watcher = asyncio.create_task(self.watch(self.proc))
            await asyncio.wait_for(self.ready.wait(), 15)
            if self.proc is None:
                raise ValueError(self.status)
            self.session = secrets.token_hex(12)
        except asyncio.CancelledError:
            await self.close()
            raise
        except (OSError, TimeoutError) as e:
            await self.close("启动失败，" + SETUP_HINT)
            raise ValueError(self.status) from e

    async def action(self, data):
        op = data.get("op")
        if op == "stop":
            await self.close()
            return "已停止 SayHand"
        if data.get("session") != self.session:
            raise ValueError("会话已变化，请核对后重新发送")
        if data.get("image") or data.get("files"):
            raise ValueError("SayHand 只接收语音和文字")
        if self.confirmation:
            if (op != "answer" or data.get("confirmation") != self.confirmation
                    or type(data.get("yes")) is not bool):
                raise ValueError("请核对操作后手动确认或拒绝")
            text = "确认" if data["yes"] else "不要"
        elif op == "resume" and self.paused:
            text = "继续"
        elif op == "send" and data.get("execute") is True and isinstance(data.get("text"), str):
            text = " ".join(data["text"].splitlines()).strip()
            if not 1 <= len(text) <= 2000 or "\0" in text:
                raise ValueError("请输入 1 至 2000 字的指令")
            # A spoken approval must not race a confirmation event still in the log buffer.
            words = "".join(c for c in text.lower() if c.isalnum())
            if re.fullmatch(r"[嗯好对我是的]*确认(确认|吧|了|好了|可以|没问题|发送|发吧|发|删除|删吧|提交|执行|操作)?"
                            r"|(yes|ok)?(confirm|confirmed|iconfirm|confirmit)", words):
                raise ValueError("确认操作请点手机上的确认按钮")
            if self.proc is None:
                if data.get("start") is not True:
                    raise ValueError("请确认启动 SayHand")
                await self.start()
        else:
            raise ValueError("请在 SayHand 标签确认指令")
        proc = self.proc
        if proc is None or proc.returncode is not None:
            raise ValueError("会话已结束，请重新发送")
        try:
            proc.stdin.write((text + "\n").encode("utf8"))
            await asyncio.wait_for(proc.stdin.drain(), 2)
        except (OSError, TimeoutError) as e:
            await self.close()
            raise ValueError("SayHand 已断开，请检查电脑") from e
        if self.proc is not proc:
            raise ValueError("会话已结束")
        if op == "answer":
            self.confirmation = self.prompt = ""
        self.status = "指令已送达"
        self.note(text, "me")
        return self.status

    async def close(self, reason="已停止控制", clear=False):
        proc, self.proc = self.proc, None
        self.session = self.confirmation = self.prompt = ""
        self.paused = False
        self.status = reason
        if clear:
            self.log.clear()
        self.ready.set()
        self.change()
        for task in (self.reader, self.watcher):
            if task and task is not asyncio.current_task():
                task.cancel()
        if proc and proc.returncode is None:
            try:
                proc.terminate()
            except ProcessLookupError:
                pass
            await proc.wait()
