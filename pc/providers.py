"""Computer-owned AI endpoints. Only public capabilities are sent to the phone."""

import asyncio
import ipaddress
import json
import os
import re
import secrets
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp


@dataclass(frozen=True)
class Provider:
    id: str
    label: str
    kind: str
    base_url: str = ""
    model: str = ""
    key_env: str = ""
    images: bool = False
    command: tuple = ()

    def public(self):
        return dict(
            id=self.id, label=self.label, kind=self.kind, images=self.images, relay=self.id == "ds"
        )


BUILTIN = (
    Provider("gpt", "Codex", "codex", images=True),
    Provider("ds", "DeepSeek", "acp", images=True),
)
PRESETS = {
    "Ollama": ("http://127.0.0.1:11434/v1", ""),
    "LM Studio": ("http://127.0.0.1:1234/v1", ""),
    "Gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY"),
    "Claude": ("https://api.anthropic.com/v1", "ANTHROPIC_API_KEY"),
    "通义千问": ("https://dashscope.aliyuncs.com/compatible-mode/v1", "DASHSCOPE_API_KEY"),
    "OpenAI": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
    "自定义接口": ("", ""),
}
MAX_EXTRA = 10


def parse(items):
    if not isinstance(items, list) or len(items) > MAX_EXTRA:
        raise ValueError(f"最多添加 {MAX_EXTRA} 个 AI 服务")
    providers = {p.id: p for p in BUILTIN}
    for item in items:
        if not isinstance(item, dict) or set(item) - {
            "id",
            "label",
            "kind",
            "base_url",
            "model",
            "key_env",
            "images",
            "command",
        }:
            raise ValueError("配置字段无效，请勿在文件中保存 API 密钥")
        fields = {}
        for key in ("id", "label", "kind", "base_url", "model", "key_env"):
            value = item.get(key, "")
            if not isinstance(value, str) or (value and not value.isprintable()):
                raise ValueError(f"{key} 必须是单行文字")
            fields[key] = value.strip()
        key = fields["id"]
        if not re.fullmatch(r"[a-z][a-z0-9_-]{0,30}", key) or key in providers or key == "pc":
            raise ValueError("服务 ID 重复或格式无效")
        if not 1 <= len(fields["label"]) <= 20 or fields["label"] in [
            "电脑输入",
            *(p.label for p in providers.values()),
        ]:
            raise ValueError("名称请用 1 到 20 个字符，且不能重名")
        if type(item.get("images", False)) is not bool:
            raise ValueError("images 必须是布尔值")
        if fields["kind"] == "chat":
            url = urlsplit(fields["base_url"])
            host = url.hostname or ""
            try:
                local = ipaddress.ip_address(host).is_loopback
            except ValueError:
                local = host == "localhost"
            if (
                not host
                or url.username is not None
                or url.password is not None
                or url.query
                or url.fragment
                or "\\" in url.netloc
                or any(c.isspace() for c in url.netloc)
                or not (url.scheme == "https" or url.scheme == "http" and local)
            ):
                raise ValueError("接口地址需要 HTTPS，只有电脑本机可使用 HTTP，不接受凭据和查询参数")
            if not fields["model"] or len(fields["model"]) > 150:
                raise ValueError("请填写模型 ID")
            if fields["key_env"] and not re.fullmatch("[A-Z_][A-Z0-9_]{0,79}", fields["key_env"]):
                raise ValueError("请填写密钥的环境变量名，不能粘贴密钥")
            if item.get("command"):
                raise ValueError("聊天接口不能指定本地命令")
        elif fields["kind"] == "acp":
            cmd = item.get("command")
            if (
                not isinstance(cmd, list)
                or not cmd
                or not all(isinstance(x, str) and x and "\x00" not in x for x in cmd)
            ):
                raise ValueError("ACP 需要程序路径和参数数组")
            if (
                not Path(cmd[0]).is_absolute()
                or Path(cmd[0]).suffix.lower() != ".exe"
                or not Path(cmd[0]).is_file()
            ):
                raise ValueError("请选择本机已安装并可信的 ACP .exe 绝对路径")
            if any(fields[k] for k in ("base_url", "model", "key_env")):
                raise ValueError("ACP 模型和凭据由本地程序配置")
            fields["command"] = tuple(cmd)
        else:
            raise ValueError("kind 只能是 chat 或 acp")
        providers[key] = Provider(**fields, images=item.get("images", False))
    return providers


def load(path):
    if not path.exists():
        return []
    data = json.loads(path.read_text("utf-8-sig"))
    parse(data)
    return data


def save(path, items):
    parse(items)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


class Chat:
    """OpenAI-compatible chat completions. Context lives only in this PC process."""

    def __init__(self, owner):
        self.owner = owner
        self.provider = owner.provider
        self.session = None
        self.closed = False
        self.supports_images = self.provider.images
        self.history = []

    async def start(self):
        self.session = secrets.token_hex(8)

    async def prompt(self, text, image, extra=""):
        p = self.provider
        if image and not p.images:
            raise ValueError("此服务未开启图片输入")
        headers = {"Accept": "text/event-stream, application/json"}
        if p.key_env:
            key = os.getenv(p.key_env)
            if not key:
                raise ValueError(f"请在电脑设置 {p.key_env} 并重新启动声桥")
            headers["Authorization"] = "Bearer " + key
        content = text + extra
        if image:
            content = [
                {"type": "text", "text": text + extra},
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + image}},
            ]
        payload = {
            "model": p.model,
            "messages": self.history + [{"role": "user", "content": content}],
            "stream": True,
        }
        url = p.base_url.rstrip("/") + "/chat/completions"
        answer = []

        def consume(event):
            usage = (event.get("usage") or {}).get("total_tokens")
            if isinstance(usage, int):
                self.owner.progress.tokens = usage
                self.owner.change()
            if "error" in event:
                raise ValueError("AI 服务返回错误，请检查模型、额度与权限")
            for choice in event.get("choices", [])[:1]:
                delta = choice.get("delta") or choice.get("message") or {}
                part = delta.get("content")
                if isinstance(part, str) and part:
                    answer.append(part)
                    self.owner.chunk(part, p.id)

        try:
            timeout = aiohttp.ClientTimeout(total=600, connect=15, sock_read=120)
            async with aiohttp.ClientSession(timeout=timeout, trust_env=False) as http:
                async with http.post(
                    url, headers=headers, json=payload, allow_redirects=False
                ) as response:
                    if response.status != 200:
                        raise ValueError(f"AI 接口返回 HTTP {response.status}，请检查地址、密钥和模型")
                    if response.content_type == "application/json":
                        consume(await response.json())
                    else:
                        finished = False
                        async for raw in response.content:
                            if not raw.startswith(b"data:"):
                                continue
                            data = raw[5:].strip()
                            if data == b"[DONE]":
                                finished = True
                                break
                            if data:
                                event = json.loads(data)
                                consume(event)
                                if any(c.get("finish_reason") for c in event.get("choices", [])):
                                    finished = True
                        if not finished:
                            raise ValueError("AI 数据流提前中断，请重试")
        except (aiohttp.ClientError, asyncio.TimeoutError, json.JSONDecodeError, UnicodeError):
            raise ValueError("连接 AI 接口失败，请检查电脑网络、接口地址和响应格式") from None
        if not answer:
            raise ValueError("服务没有返回可显示的文字")
        # Never resend a previous photo to a provider.
        self.history.extend(
            [
                {"role": "user", "content": text},
                {"role": "assistant", "content": "".join(answer)[-16000:]},
            ]
        )
        self.history = self.history[-16:]

    async def close(self):
        self.closed = True
        self.history.clear()
