"""Exercise a disposable loopback-only bridge without any phone, API or real clipboard."""

import asyncio
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

if sys.platform != "win32":
    raise unittest.SkipTest("The desktop bridge requires Windows")
import aiohttp
from aiohttp import web

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
import bridge
import monitor
from PIL import Image
from transfers import safe_name


class BridgeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        with patch.object(bridge, "address", return_value=("127.0.0.1", None)):
            self.b = bridge.Bridge(self.root)
        app = web.Application()
        app.router.add_post("/{name}", self.b.call)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        await web.TCPSite(self.runner, "127.0.0.1", 0, ssl_context=self.b.ctx).start()
        self.endpoint = f"https://127.0.0.1:{self.runner.addresses[0][1]}/"
        self.ssl = aiohttp.Fingerprint(bytes.fromhex(self.b.pin))
        self.http = aiohttp.ClientSession(trust_env=False)

    async def asyncTearDown(self):
        await self.http.close()
        await self.runner.cleanup()
        self.tmp.cleanup()

    async def post(self, path, body=None, status=200):
        async with self.http.post(self.endpoint + path, json=body or {}, ssl=self.ssl) as response:
            self.assertEqual(response.status, status)
            if response.content_type == "application/json":
                return await response.json()

    async def pair(self):
        payload = {"device": "test", "key": self.b.key}
        token = (await self.post("pair", payload))["token"]
        await self.post("pair", payload, 400)
        self.assertNotIn(token, self.b.config.read_text(encoding="utf-8"))
        self.http.headers["Authorization"] = "Bearer " + token

    async def test_pairing_replay_and_revocation(self):
        await self.post("state", status=401)
        await self.post("pair", {"key": "invalid"}, 400)
        await self.pair()
        await self.post("state")
        with patch.object(bridge, "paste", return_value="fixture") as paste:
            payload = dict(nonce="fake-action-12345", op="send", to="pc", hwnd="1", text="test")
            await self.post("action", payload)
            await self.post("action", payload)
            paste.assert_called_once()
        await self.b.clear()
        await self.post("state", status=401)

    async def test_provider_sync_does_not_transfer_secrets(self):
        await self.pair()
        before = await self.post("state")
        self.assertNotIn("agents", await self.post("state?rev=" + before["rev"]))
        items = [
            dict(
                id="extra",
                kind="chat",
                label="Demo",
                base_url="https://example.invalid/v1",
                model="some-model",
                key_env="PRIVATE_TEST_ENV",
            )
        ]
        await self.b.update_providers(items)
        after = await self.post("state?rev=" + before["rev"])
        self.assertIn("extra", after["agents"])
        self.assertNotIn("PRIVATE_TEST_ENV", str(after))
        self.assertNotIn("example.invalid", str(after))
        self.assertNotIn("some-model", str(after))
        await self.b.update_providers([])
        self.assertNotIn("extra", (await self.post("state"))["agents"])

    async def test_sayhand_is_local_opt_in_and_revoked_on_repair(self):
        await self.pair()
        payload = dict(nonce="hand-test-123456", to="@sayhand", op="send",
                       execute=True, start=True, text="打开记事本", session="")
        await self.post("action", payload, 400)
        await self.post("action", dict(payload, op="install"), 400)
        await self.post("relay", status=404)
        with patch.object(bridge.sayhand, "check_settings"), patch.object(
            self.b.hand, "action", return_value="ok"
        ) as send:
            await self.b.allow_hand(True)
            await self.post("action", payload)
            await self.post("action", payload)
            send.assert_awaited_once()
            self.b.hand.note("private")
            await self.b.clear()
            self.assertNotIn("sayhand_enabled", self.b.cfg)
            self.assertFalse(self.b.hand.log)
            await self.post("action", payload, 401)
            await self.pair()
            await self.post("action", payload, 400)

    def test_focus_guard(self):
        with (
            patch.object(bridge, "target", return_value=(1, "fixture")),
            patch.object(bridge, "win32clipboard") as cb,
        ):
            with self.assertRaises(ValueError):
                bridge.paste("test", None, "2")
            cb.OpenClipboard.assert_not_called()

    def test_enter_only_when_target_stays_valid(self):
        with (
            patch.object(bridge, "target", return_value=(1, "ChatGPT")),
            patch.object(bridge, "win32clipboard"),
            patch.object(bridge, "win32api") as api,
            patch.object(bridge, "win32gui") as gui,
            patch.object(bridge, "ai_window") as identity,
            patch.object(bridge.time, "sleep"),
        ):
            api.GetAsyncKeyState.return_value = 0
            gui.GetForegroundWindow.return_value = 1
            identity.return_value = "active"

            def keys():
                return [call.args[0] for call in api.keybd_event.call_args_list]

            bridge.paste("test", None, "1")
            self.assertEqual(keys(), [17, 86, 86, 17])
            api.reset_mock()
            bridge.paste("test", None, "1", "active")
            self.assertEqual(keys(), [17, 86, 86, 17, 13, 13])
            api.reset_mock()
            identity.side_effect = ["active", "active", "changed"]
            with self.assertRaises(ValueError):
                bridge.paste("test", None, "1", "active")
            self.assertNotIn(13, keys())
        self.assertFalse(bridge.ai_window(1, "powershell"))

    async def raw(self, path, data, status=200):
        async with self.http.post(self.endpoint + path, data=data, ssl=self.ssl) as response:
            self.assertEqual(response.status, status)
            if response.content_type == "application/json":
                return await response.json()

    async def test_upload_stream_and_inbox(self):
        await self.raw("upload?name=abc", b"abc", 401)
        await self.pair()
        data = bytes(range(256)) * 25600
        entry = await self.raw("upload?name=../../video.mp4", io.BytesIO(data))
        inbox = self.b.inbox
        stored = inbox.refs[entry["id"]][0]
        self.assertEqual(stored.parent, inbox.path)
        self.assertEqual(stored.read_bytes(), data)
        self.assertIn(str(stored), inbox.attach([entry["id"]], "codex"))
        with self.assertRaises(ValueError):
            inbox.attach([entry["id"]], "chat")
        with self.assertRaises(ValueError):
            inbox.attach([str(stored)], "codex")
        text = await self.raw("upload?name=abc.txt", b"example")
        self.assertIn("example", inbox.attach([text["id"]], "chat"))
        self.assertNotIn("example", str(self.b.info()))
        self.assertEqual(safe_name("con.txt"), "attachment.bin")
        self.assertTrue(safe_name("shortcut.lnk").endswith(".download"))
        await self.b.clear()
        self.assertTrue(stored.exists())
        with self.assertRaises(ValueError):
            inbox.attach([entry["id"]], "codex")

    async def test_revoke_during_transfer(self):
        await self.pair()

        async def pieces():
            yield b"first"
            for _ in range(60):
                if self.b.inbox.lock.locked():
                    break
                await asyncio.sleep(0.01)
            await self.b.clear()
            yield b"second"

        await self.raw("upload?name=partial.mp4", pieces(), 401)
        self.assertFalse(list(self.b.inbox.path.iterdir()))

    async def test_video_frame_lifecycle(self):
        await self.pair()
        await self.raw("frame", b"not a jpeg", 400)
        buf = io.BytesIO()
        Image.new("RGB", (120, 60), "green").save(buf, "JPEG")
        await self.raw("frame", buf.getvalue())
        self.assertEqual(Image.open(io.BytesIO(self.b.inbox.latest())).size, (120, 60))
        await self.raw("frame", b"")
        self.assertIsNone(self.b.inbox.latest())
        self.assertFalse(list(self.b.inbox.path.iterdir()))

    async def test_desktop_async_question(self):
        await self.pair()
        path = self.root / "fake.jsonl"

        def log(**payload):
            with path.open("a", encoding="utf8") as f:
                f.write(json.dumps(dict(type="response_item", payload=payload)) + "\n")

        log(
            type="function_call",
            name="request_user_input_async",
            call_id="a",
            arguments=json.dumps(dict(questions=[dict(title="Test?", options=["yes", "no"])])),
        )
        log(type="function_call_output", call_id="a", output='{"accepted":true}')
        log(type="function_call_output", call_id="unrelated", output="ignored")
        feed = self.b.feed
        feed.select(path)
        feed.stamp = path.stat().st_mtime_ns
        feed.data = monitor.events(path)
        q = feed.data["question"]
        self.assertEqual(q["items"][0]["options"], ["yes", "no"])
        payload = dict(to="pc", op="answer", id=q["id"], answer=["yes"], hwnd="1", direct="key")
        with patch.object(bridge, "paste", return_value="fixture") as p:
            await self.b.action(payload)
            p.assert_called_once_with("yes", None, "1", "key")
            with self.assertRaises(ValueError):
                await self.b.action(payload)
        reply = json.dumps([dict(questionItemId=json.dumps(["request_user_input_async", "a", 0]))])
        log(
            type="message",
            role="user",
            content=[
                dict(
                    text="<send_user_message_question_reply>"
                    + reply
                    + "</send_user_message_question_reply>"
                )
            ],
        )
        self.assertIsNone(monitor.events(path)["question"])
