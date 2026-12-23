"""All network traffic in these tests goes to a temporary loopback server."""

import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp import web

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
from agents import RPC, Agent
from interaction import reply_card
from providers import parse


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls = []

        async def handler(request):
            data = await request.json()
            self.calls.append((request.headers.get("Authorization"), data))
            if data["model"] == "failed":
                return web.Response(status=401, text="internal service diagnostics")
            if data["model"] == "json":
                return web.json_response({"choices": [{"message": {"content": "ready"}}]})
            result = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
            await result.prepare(request)
            for delta in [{"reasoning_content": "private"}, {"content": "你"}, {"content": "好"}]:
                data = json.dumps({"choices": [{"delta": delta}]}, ensure_ascii=False)
                await result.write(("data: " + data + "\n\n").encode())
            await result.write(b"data: [DONE]\n\n")
            await result.write_eof()
            return result

        app = web.Application()
        app.router.add_post("/v1/chat/completions", handler)
        self.server = web.AppRunner(app)
        await self.server.setup()
        site = web.TCPSite(self.server, "127.0.0.1", 0)
        await site.start()
        self.sample = {
            "id": "local",
            "label": "本地",
            "kind": "chat",
            "model": "stream",
            "images": True,
            "base_url": f"http://127.0.0.1:{self.server.addresses[0][1]}/v1",
            "key_env": "VIBELINK_TEST_KEY",
        }
        self.env = patch.dict(os.environ, {"VIBELINK_TEST_KEY": "synthetic"})
        self.env.start()

    async def asyncTearDown(self):
        self.env.stop()
        await self.server.cleanup()

    def agent(self, **extra):
        p = parse([{**self.sample, **extra}])["local"]
        return Agent(p.id, Path.cwd, lambda: None, p)

    async def test_stream_and_context(self):
        a = self.agent()
        a.send("图片", "image")
        await a.job
        self.assertEqual(a.log[-1]["text"], "你好")
        self.assertNotIn("private", str(a.state()))
        a.send("继续", None)
        await a.job
        self.assertEqual(self.calls[0][0], "Bearer synthetic")
        self.assertIn("image_url", str(self.calls[0][1]))
        self.assertNotIn("image_url", str(self.calls[1][1]))
        self.assertEqual(len(self.calls[1][1]["messages"]), 3)
        await a.reset()
        self.assertFalse(a.log)
        a.send("重启", None)
        await a.job
        self.assertEqual(len(self.calls[-1][1]["messages"]), 1)

    async def test_json_error_and_privacy(self):
        a = self.agent(model="json")
        a.send("test", None)
        await a.job
        self.assertEqual(a.log[-1]["text"], "ready")
        self.assertSetEqual(set(a.provider.public()), {"id", "label", "kind", "images", "relay"})
        denied = self.agent(model="failed")
        denied.send("test", None)
        await denied.job
        self.assertNotIn("internal", str(denied.log))
        self.assertIn("401", denied.log[-1]["text"])
        self.assertFalse(denied.client.history)
        with self.assertRaises(ValueError):
            self.agent(images=False).send("test", "photo")

    async def test_attachment_not_replayed_and_plain_choices(self):
        a = self.agent()
        a.send("first", None, extra="only-in-first-call")
        await a.job
        self.assertIn("only-in-first-call", str(self.calls[0]))
        self.assertNotIn("only-in-first-call", str(a.state()))
        a.reply = reply_card("选哪个？\nA. 修改样式\nB. 先跑测试")
        self.assertEqual(a.reply["items"][0]["options"], ["修改样式", "先跑测试"])
        uid = a.reply["id"]
        a.answer(uid, ["先跑测试"])
        await a.job
        self.assertNotIn("only-in-first-call", str(self.calls[1]))
        self.assertEqual(self.calls[1][1]["messages"][-1]["content"], "先跑测试")
        with self.assertRaises(ValueError):
            a.answer(uid, ["重复回答"])

    async def test_codex_tools_and_questions(self):
        a = Agent("gpt", Path.cwd, lambda: None)
        rpc = RPC(a, "gpt")
        rpc.session = "demo"
        events = []
        rpc.write = events.append
        item = dict(id="tool-1", type="fileChange", changes=[dict(path="source.java")])
        rpc.handle("item/started", dict(item=item))
        rpc.handle("item/completed", dict(item=dict(**item, status="completed")))
        rpc.handle("thread/tokenUsage/updated", dict(tokenUsage=dict(last=dict(totalTokens=512))))
        rpc.handle("turn/plan/updated", dict(plan=[dict(step="测试", status="inProgress")]))
        progress = a.state()["progress"]
        self.assertEqual([progress[k] for k in ("tools", "finished", "files", "tokens")], [1, 1, 1, 512])
        self.assertIn("测试", progress["plan"])
        request = dict(
            id=7,
            method="item/tool/requestUserInput",
            params=dict(
                questions=[
                    dict(
                        id="q1", question="先做什么？", options=[dict(label="测试", description="跑测试")]
                    ),
                    dict(id="q2", question="说明", options=None),
                ]
            ),
        )
        a.request(rpc, request)
        q = a.state()["question"]
        self.assertEqual(q["items"][0]["hints"], ["跑测试"])
        with self.assertRaises(ValueError):
            a.answer(q["id"], ["测试"])
        a.answer(q["id"], ["测试", "先检查"])
        self.assertEqual(events[-1]["result"]["answers"]["q2"]["answers"], ["先检查"])
        rpc.handle("serverRequest/resolved", dict(requestId=7))
        self.assertIsNone(a.state()["question"])
        request["params"]["questions"][0]["isSecret"] = True
        a.request(rpc, request)
        self.assertIsNone(a.state()["question"])
        self.assertIn("error", events[-1])
        a.request(
            rpc,
            dict(
                id=8,
                method="item/permissions/requestApproval",
                params=dict(permissions={"network": {"enabled": True}}),
            ),
        )
        a.answer(a.state()["question"]["id"], "deny")
        self.assertEqual(events[-1]["result"], {"scope": "turn", "permissions": {}})

    def test_validation(self):
        for bad in [
            {"id": "ds"},
            {"id": "pc"},
            {"label": "Codex"},
            {"api_key": "value"},
            {"base_url": "http://example.org/v1"},
            {"base_url": "https://x:y@example.org"},
            {"key_env": "not-a-variable"},
            {"kind": "acp", "command": ["unknown.exe"]},
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse([{**self.sample, **bad}])

    @unittest.skipUnless(sys.platform == "win32", "Windows ACP programs use .exe files")
    async def test_custom_acp_events(self):
        p = parse(
            [{"id": "editor", "label": "编辑器", "kind": "acp", "command": [sys.executable, "demo"]}]
        )["editor"]
        a = Agent(p.id, Path.cwd, lambda: None, p)
        rpc = RPC(a, p.id)
        rpc.session = "fixture"
        rpc.handle(
            "session/update",
            {
                "sessionId": "fixture",
                "update": {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": "OK"},
                },
            },
        )
        self.assertEqual(a.log[-1]["text"], "OK")
        rpc.handle(
            "session/update",
            {
                "sessionId": "other",
                "update": {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": "no"},
                },
            },
        )
        self.assertEqual(a.log[-1]["text"], "OK")
        sent = []
        rpc.write = sent.append
        a.request(
            rpc,
            dict(
                id=7,
                method="session/request_permission",
                params=dict(
                    toolCall={"title": "edit"}, options=[dict(kind="allow_once", optionId="once")]
                ),
            ),
        )
        uid = a.state()["question"]["id"]
        a.answer(uid, "allow")
        self.assertEqual(sent[-1]["result"]["outcome"]["optionId"], "once")
        with self.assertRaises(ValueError):
            a.answer(uid, "allow")


if __name__ == "__main__":
    unittest.main()
