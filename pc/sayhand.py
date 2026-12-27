"""SayHand on this PC. Commands go to the owned process's stdin, never to a shell."""
import asyncio
import io
import json
import os
import subprocess
import wave
import re
import time
from pathlib import Path

import aiohttp
import psutil

HOME = Path(os.environ.get("SAYHAND_HOME") or Path.home() / "SayHand")
EXE = HOME / "sayhand.exe"
ASR = "https://api.deepseek.com/v1/tools/asr"


def cloud_key():
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not key and (HOME / ".env").is_file():
        for line in (HOME / ".env").read_text("utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "DEEPSEEK_API_KEY":
                key = value.strip().strip("'\"")
                break
    if not key:
        raise ValueError("请检查 SayHand 的 DeepSeek 密钥，或改用本机识别")
    return key


async def transcribe(pcm, rate):
    audio = io.BytesIO()
    with wave.open(audio, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", ""))
        wav.writeframes(pcm)
    form = aiohttp.FormData()
    form.add_field("file", audio.getvalue(), filename="speech.wav", content_type="audio/wav")
    headers = {"Authorization": "Bearer " + cloud_key()}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as client:
            async with client.post(ASR, data=form, headers=headers, allow_redirects=False) as r:
                if r.status != 200:
                    raise ValueError(f"SayHand 云端识别失败（{r.status}），可切换本机识别")
                text = (await r.json()).get("text", "").strip()
    except (aiohttp.ClientError, TimeoutError, json.JSONDecodeError):
        raise ValueError("无法连接 SayHand 识别服务，可切换本机识别") from None
    if not text:
        raise ValueError("没听清，请再说一遍")
    return text


ACTIONS = {
    "click": "点击", "double_click": "双击", "right_click": "右击", "move": "移动光标",
    "drag": "拖动", "scroll": "滚动", "type_text": "输入文字", "open_app": "打开应用",
    "hotkey": "使用快捷键", "pause": "等待", "wait": "等待画面变化", "reply": "回复",
    "look_closer": "放大查看", "look_back": "查看之前画面", "switch_display": "切换屏幕",
    "ask_confirm": "请求确认", "draw": "标注画面",
}


class SayHand:
    def __init__(self):
        self.reset()

    def reset(self):
        self.proc = None
        self.status = "等待指令"
        self.log = None
        self.offset = 0
        self.paused = False
        self.confirming = False
        self.display = 1
        self.point = None
        self.point_time = 0
        self.steps = 0
        self.timeline = []
        self.signal = None
        self.reply = ""
        self.reader = None

    def note(self, text, kind="step"):
        self.timeline.append(dict(type=kind, text=text[:1000]))
        self.timeline = self.timeline[-12:]

    def notify(self, kind, text):
        self.signal = dict(id=str(time.time_ns()), kind=kind, text=text[:500])
        self.note(text, "error" if kind == "error" else "ai")

    async def output(self, proc):
        async for raw in proc.stdout:
            if proc is not self.proc:
                return
            line = raw.decode("utf8", "replace").strip()
            if line.startswith("→ 回复："):
                self.reply = line[5:][:500]
                self.note(self.reply, "ai")

    def handle_event(self, row):
        event = row.get("ev")
        if event in ("session_open", "resume", "task_end", "session_closed"):
            self.paused = False
        if event == "confirm_asked":
            self.confirming = True
        elif event in ("confirm_answer", "session_closed", "session_open", "task_end"):
            self.confirming = False
        if event == "display":
            self.display = row["to"]
            self.point = None
        elif event == "ask":
            self.display = row.get("screen", self.display)
            if not self.paused:
                self.status = "正在查看屏幕"
        elif event in ("call", "step"):
            action = row.get("action", "")
            if isinstance(action, dict):
                action = action.get("name", "")
            label = ACTIONS.get(action.partition("(")[0], "分析画面")
            self.status = label
            if event == "step":
                self.steps += 1
                result = str(row.get("result", ""))
                self.note(f"{self.steps} · {label}" + ("" if result.startswith("Done") else "（未完成）"))
                match = re.match(r"(?:move|click|double_click|right_click|scroll|drag)\((-?\d+), (-?\d+)", action)
                if match:
                    self.point = [int(n) for n in match.groups()]
                    self.point_time = time.monotonic()
            elif label in ("放大查看", "切换屏幕", "等待画面变化"):
                self.note(label)
        elif event == "takeover":
            self.paused = True
            self.notify("pause", "人工接管，任务已暂停")
        elif event == "task_end":
            done = row.get("why") == "完成"
            self.status = "已完成" if done else "任务结束"
            summary = f"SayHand {self.status}，共 {row.get('steps', self.steps)} 步"
            self.notify("done" if done else "end", self.reply or summary)
            self.reply = ""
            self.steps = 0
            self.point = None
        elif event in ("ask_failed", "confirm_asked"):
            confirm = event == "confirm_asked"
            self.status = "等待确认，请核对电脑画面" if confirm else "模型请求失败，请检查 SayHand"
            self.notify("confirm" if confirm else "error", self.status)
        elif event in ("session_open", "resume", "confirm_answer", "session_closed"):
            self.status = {"session_open": "已就绪", "resume": "已继续",
                           "confirm_answer": "已收到确认回复", "session_closed": "会话已结束"}[event]

    def state(self):
        if self.proc and self.proc.returncode is not None:
            self.proc = None
            self.status = "进程已退出，请检查 SayHand 配置"
            self.notify("error", self.status)
        if self.proc:
            if not self.log:
                self.log = next((HOME / "logs").glob(f"run-*-{self.proc.pid}.jsonl"), None)
            if self.log:
                with self.log.open("rb") as events:
                    events.seek(self.offset)
                    for line in events:
                        if not line.endswith(b"\n"):
                            break
                        self.offset += len(line)
                        try:
                            self.handle_event(json.loads(line))
                        except (ValueError, KeyError, TypeError):
                            continue
        running = self.proc is not None
        paused = running and self.paused
        return dict(running=running, paused=paused, display=self.display, log=list(self.timeline),
                    signal=self.signal, steps=self.steps,
                    status="操作电脑后已暂停，发送「继续」恢复" if paused else self.status)

    async def send(self, text):
        text = " ".join(text.splitlines()).strip()
        if not text or len(text) > 2000:
            raise ValueError("请输入 1 至 2000 字的 SayHand 指令")
        if not self.state()["running"]:
            if not EXE.is_file():
                raise ValueError("请先在电脑安装 SayHand 并配置 SAYHAND_HOME")
            if any((p.info["name"] or "").lower() == "sayhand.exe"
                   for p in psutil.process_iter(["name"])):
                raise ValueError("请先退出单独打开的 SayHand，再由声桥启动")
            self.reset()
            self.log, self.offset, self.status = None, 0, "正在启动"
            self.proc = await asyncio.create_subprocess_exec(
                str(EXE), "run", "--start", "--execute", cwd=str(HOME),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if self.proc.stdout:
                self.reader = asyncio.create_task(self.output(self.proc))
            for _ in range(100):
                await asyncio.sleep(0.1)
                if self.state()["status"] != "正在启动":
                    break
            if not self.proc or self.status == "正在启动":
                await self.close()
                raise ValueError("SayHand 启动失败，请检查密钥、显示器和运行日志")
        self.proc.stdin.write((text + "\n").encode("utf8"))
        await self.proc.stdin.drain()
        self.status = "指令已送达"
        self.note(text, "me")

    async def close(self):
        proc, self.proc = self.proc, None
        self.reset()
        self.status = "已停止"
        if proc and proc.returncode is None:
            try:
                proc.stdin.write("停止\n".encode("utf8"))
                await proc.stdin.drain()
                await asyncio.sleep(0.4)
            except (BrokenPipeError, ConnectionResetError):
                pass
            if proc.returncode is None:
                proc.terminate()
            await proc.wait()
