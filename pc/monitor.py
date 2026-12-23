"""Local, read-only desktop feed. The phone cannot choose a file."""

import asyncio
import hashlib
import json
import os
import time
from datetime import datetime
from pathlib import Path

import zstandard
from interaction import question_items, reply_card

CAP = 3 * 1024 * 1024


def recent():
    codex = Path(os.getenv("CODEX_HOME", str(Path.home() / ".codex"))) / "sessions"
    dsh = Path(os.getenv("DSH_HOME", str(Path.home() / ".dsh"))) / "sessions"
    out = []
    for root, pattern, name in (
        (codex, "*/*/*/rollout-*.jsonl", "Codex"),
        (dsh, "*/*/session.v4.jsonl.zstd", "DeepSeek"),
    ):
        paths = []
        for p in root.glob(pattern):
            try:
                st = p.stat()
                if st.st_size > 500:
                    paths.append((st.st_mtime, p))
            except OSError:
                pass
        for m, p in sorted(paths, reverse=True)[:20]:
            try:
                first = chunks(p, True).split(b"\n")[0]
                head = json.loads(first)
                folder = Path((head.get("payload") or head).get("cwd", "")).name
                if head.get("delegationDepth", 0):
                    continue
                date = time.strftime("%m-%d  %H:%M", time.localtime(m))
                ident = (p.stem if name == "Codex" else p.parent.name)[-6:]
                out.append((m, f"{date}   {name}   /   {folder[:30]}  ·  {ident}", p))
            except Exception:
                pass
    return sorted(out, reverse=True)


def chunks(path, first=False):
    with path.open("rb") as f:
        if path.suffix != ".zstd":
            if first:
                return f.readline(256000)
            f.seek(max(path.stat().st_size - CAP, 0))
            return f.read(CAP)
        with zstandard.ZstdDecompressor(max_window_size=128 * 1024 * 1024).stream_reader(
            f, read_across_frames=True
        ) as r:
            if first:
                return r.read(8192)
            tail = b""
            while True:
                data = r.read(1024 * 1024)
                if not data:
                    return tail
                tail = (tail + data)[-CAP:]


def events(path):
    dsh = path.suffix == ".zstd"
    name = "DeepSeek" if dsh else "Codex"
    logs = []
    status = "查看中"
    pending = {}
    started = ended = 0
    tools = chars = tokens = 0

    def uid(x):
        return hashlib.sha256((str(path) + str(x)).encode()).hexdigest()[:24]

    def add(kind, text):
        if not isinstance(text, str) or not text.strip():
            return
        row = dict(type=kind, text=text.strip()[-4500:])
        if not logs or row != logs[-1]:
            logs.append(row)

    for line in chunks(path).splitlines():
        if not line or len(line) > 512000:
            continue
        try:
            r = json.loads(line)
            t = r.get("type")
            try:
                stamp = datetime.fromisoformat(
                    str(r.get("timestamp", "")).replace("Z", "+00:00")
                ).timestamp()
            except ValueError:
                stamp = 0
            if (
                t == "turn/start"
                or t == "event_msg"
                and (r.get("payload") or {}).get("type") == "task_started"
            ):
                pending.clear()
                started = stamp
                ended = tools = chars = tokens = 0
            if dsh:
                d = r.get("data", {})
                if t == "turn/start":
                    status = "运行中"
                elif t == "turn/end":
                    status = "本轮结束"
                    ended = stamp
                elif t == "tool/call":
                    tools += 1
                    add("step", "调用工具 · " + str(d.get("name", ""))[:60])
                elif t == "approval/asked":
                    status = "请在电脑授权"
                    add("step", "需要授权 · " + str(d.get("toolName", ""))[:60])
                elif t == "approval/decided":
                    status = "运行中"
                elif t == "assistant/message":
                    for block in d.get("message", {}).get("content", []):
                        if block.get("type") == "text":
                            chars += len(block.get("text") or "")
                            add("ai", block.get("text"))
            else:
                p = r.get("payload", {})
                k = p.get("type")
                if t == "event_msg":
                    if k == "task_started":
                        status = "运行中"
                    elif k in ("task_complete", "turn_aborted"):
                        status = "本轮结束"
                        pending.clear()
                        ended = stamp
                    elif k == "token_count":
                        used = ((p.get("info") or {}).get("last_token_usage") or {}).get("total_tokens")
                        if isinstance(used, int):
                            tokens = used
                    elif k == "agent_message":
                        add("ai", p.get("message"))
                elif t == "response_item":
                    if k == "message" and p.get("role") == "user":
                        for block in p.get("content") or []:
                            text = (block.get("text") or "").strip()
                            tag = "<send_user_message_question_reply>"
                            if text.startswith(tag):
                                for answer in json.loads(text[len(tag) :].split("</", 1)[0]):
                                    ids = json.loads(answer.get("questionItemId", "[]"))
                                    if len(ids) >= 2:
                                        pending.pop(ids[1], None)
                                if not pending:
                                    status = "运行中"
                    elif (
                        k == "message"
                        and p.get("role") == "assistant"
                        and p.get("phase") in ("commentary", "final_answer", None)
                    ):
                        for block in p.get("content", []):
                            if block.get("type") == "output_text":
                                chars += len(block.get("text") or "")
                                add("ai", block.get("text"))
                        if p.get("phase") == "final_answer":
                            status = "本轮结束"
                    elif k == "function_call":
                        fn = str(p.get("name", ""))
                        if fn.endswith("request_user_input") or fn.endswith("request_user_input_async"):
                            args = json.loads(p.get("arguments", "{}"))
                            items = question_items(args.get("questions", []))
                            for q in items:
                                add("ai", q["title"])
                            call = p.get("call_id")
                            if items and call:
                                pending[call] = dict(id=uid(call), type="desktop", items=items)
                                status = "等你回复"
                            else:
                                status = "请在电脑确认"
                        else:
                            tools += 1
                            add("step", "调用工具 · " + fn[:60])
                    elif k == "function_call_output" and p.get("call_id") in pending:
                        try:
                            accepted = json.loads(p.get("output", "")).get("accepted") is True
                        except (AttributeError, ValueError, TypeError):
                            accepted = False
                        if not accepted:
                            pending.pop(p["call_id"], None)
                            if not pending:
                                status = "运行中"
        except (AttributeError, ValueError, TypeError, KeyError, IndexError):
            continue
    if not logs:
        add("step", "已连接桌面任务，等待下一条消息")
    card = next(iter(pending.values()), None)
    if not card and logs[-1]["type"] == "ai" and status == "本轮结束":
        card = reply_card(logs[-1]["text"], uid(str(started) + logs[-1]["text"]))
        if card:
            card["type"] = "desktop"
    return dict(
        status="等你回复" if card else status,
        name=name,
        log=logs[-18:],
        question=card,
        pending=len(pending) or int(bool(card)),
        progress=dict(
            elapsed=max(0, int((ended or time.time()) - started)) if started else 0,
            running=bool(started and not ended),
            tools=tools,
            characters=chars,
            tokens=tokens,
        ),
    )


class Feed:
    def __init__(self, changed):
        self.path = self.stamp = None
        self.data = None
        self.changed = changed
        self.replied = set()

    def select(self, path):
        self.path = path
        self.stamp = None
        self.data = None
        self.replied.clear()
        self.changed()

    async def loop(self):
        while True:
            path = self.path
            if path:
                try:
                    stamp = path.stat().st_mtime_ns
                    if stamp != self.stamp:
                        data = await asyncio.to_thread(events, path)
                        if path == self.path:
                            if (data.get("question") or {}).get("id") in self.replied:
                                data.update(question=None, status="已转交电脑", pending=0)
                            self.stamp = stamp
                            if self.data != data:
                                self.data = data
                                self.changed()
                except Exception:
                    if path == self.path and self.data is not None:
                        self.data = None
                        self.changed()
            await asyncio.sleep(1.4)
