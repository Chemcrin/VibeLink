"""Exercise a disposable loopback-only bridge without any phone, API or real clipboard."""

import asyncio
import base64
import hashlib
import io
import json
import os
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

    async def test_update_requires_pairing_and_tracks_replacement(self):
        await self.post("update", status=401)
        await self.pair()
        apk = self.root / "update.apk"
        for stamp, value in enumerate((b"old", b"new"), start=1700000000):
            apk.write_bytes(value)
            os.utime(apk, (stamp, stamp))
            with patch.object(bridge, "APK", apk):
                info = await self.post("state")
                self.assertEqual(info["apkSha256"], hashlib.sha256(value).hexdigest())
                self.assertEqual(base64.b64decode((await self.post("update"))["apk"]), value)

    async def test_screen_is_read_only_and_on_demand(self):
        with patch.object(bridge, "screen_frame", create=True, return_value=(b"jpeg", 2, None)) as grab, \
             patch.object(self.b, "action") as action:
            await self.post("screen", status=401)
            await self.pair()
            await self.post("state")
            grab.assert_not_called()
            first = await self.post("screen", {"monitor": 2})
            grab.assert_called_once_with(2, "高清", None)
            self.assertEqual(first["count"], 2)
            self.assertEqual(base64.b64decode(first["jpeg"]), b"jpeg")
            again = await self.post("screen", {"monitor": 2, "last": first["rev"]})
            self.assertNotIn("jpeg", again)
            self.b.screen_off.touch()
            self.assertTrue((await self.post("screen"))["blocked"])
            self.assertEqual(grab.call_count, 2)
            action.assert_not_called()

    async def test_screen_cannot_return_frames_after_revocation_or_switch_off(self):
        await self.pair()
        def revoke(*_):
            self.b.cfg.pop("digest")
            return b"private", 1, None

        def disable(*_):
            self.b.screen_off.touch()
            return b"private", 1, None

        with patch.object(bridge, "screen_frame", create=True, side_effect=revoke):
            await self.post("screen", status=401)
        await self.pair()
        with patch.object(bridge, "screen_frame", create=True, side_effect=disable):
            self.assertEqual(await self.post("screen"), {"blocked": True})

    async def test_offer_is_bound_to_one_file_and_pairing(self):
        await self.post("receive", status=401)
        await self.pair()
        await self.post("receive", status=400)
        path = self.root / "report.txt"
        content = os.urandom(600000)
        path.write_bytes(content)
        self.b.offer = (path, len(content), path.stat().st_mtime_ns, "offer-1")
        info = await self.post("receive")
        self.assertEqual(info, dict(name=path.name, size=len(content), id="offer-1"))
        await self.post("receive", dict(id="other", offset=0), 400)
        await self.post("receive", dict(id="offer-1", offset=-1), 400)
        chunks = []
        for offset in (0, 524288):
            reply = await self.post("receive", dict(id="offer-1", offset=offset))
            chunks.append(base64.b64decode(reply["data"]))
        self.assertEqual(b"".join(chunks), content)
        await self.b.clear()
        self.assertIsNone(self.b.offer)

    async def test_pause_resume_and_automatic_confirmation(self):
        await self.pair()
        hand = self.b.hand
        with patch.object(hand, "state", side_effect=lambda: {"paused": hand.paused}), \
             patch.object(hand, "send") as send:
            hand.handle_event(dict(ev="takeover"))
            request = dict(to="@sayhand", op="resume", nonce="resume-request-1")
            await self.post("action", request)
            await self.post("action", request)
            await self.post("action", dict(request, nonce="resume-request-2"), 400)
            hand.handle_event(dict(ev="confirm_asked"))
            await self.post("action", dict(to="@sayhand", op="send", execute=True, handsfree=True,
                                          nonce="speech-confirm-01", text="确认"), 400)
            send.assert_awaited_once_with("继续")

    async def test_sayhand_optional(self):
        await self.pair()
        with patch.object(bridge.sayhand, "EXE", self.root / "missing.exe"):
            self.assertIsNone((await self.post("state"))["sayhand"])

    @patch.object(bridge.sayhand, "EXE", Path(__file__))
    async def test_follow_display_quality_and_notifications(self):
        await self.pair()
        await self.post("alerts", status=200)
        self.b.hand.handle_event(dict(ev="call", action={"name": "type_text", "chars": 15}))
        self.assertEqual(self.b.hand.status, "输入文字")
        self.b.hand.handle_event(dict(ev="display", to=2))
        self.b.hand.handle_event(dict(ev="step", action="click(430, 512)", result="Done"))
        with patch.object(self.b.hand, "state", return_value=dict(running=True, display=2)), \
             patch.object(bridge, "screen_frame", return_value=(b"frame", 2, [0.4, 0.8])) as grab:
            response = await self.post("screen", dict(monitor=1, follow=True, quality="原画"))
            grab.assert_called_once_with(2, "原画", [430, 512])
            self.assertTrue(response["target"])
            self.assertEqual(response["monitor"], 2)
            self.assertEqual(response["cursor"], [0.4, 0.8])
            await self.post("screen", dict(quality="unknown"), 400)
        self.b.hand.handle_event(dict(ev="task_end", why="完成", steps=1))
        first = (await self.post("alerts"))["sayhand"]["signal"]
        self.assertEqual(first["kind"], "done")
        self.assertEqual(first, (await self.post("state"))["sayhand"]["signal"])

    async def test_voice_engine_is_explicit(self):
        await self.pair()
        pcm = b"\x01\x00" * 8000
        with patch.object(bridge.sayhand, "transcribe", return_value="cloud") as cloud, \
             patch.object(self.b.speech, "decode", return_value="local") as local:
            for suffix, result in (("", "local"), ("&asr=sayhand", "cloud")):
                async with self.http.post(
                    self.endpoint + "voice?rate=16000" + suffix, data=pcm, ssl=self.ssl
                ) as r:
                    self.assertEqual((await r.json())["text"], result)
            cloud.assert_awaited_once_with(pcm, 16000)
            local.assert_called_once_with(pcm, 16000)

    async def test_sayhand_requires_opt_in_and_deduplicates(self):
        payload = dict(to="@sayhand", op="send", text="停止", nonce="sayhand-command-001")
        with patch.object(self.b.hand, "send") as send, patch.object(self.b.hand, "close") as close:
            await self.post("action", dict(payload, execute=True), 401)
            await self.pair()
            await self.post("action", payload, 400)
            send.assert_not_called()
            await self.post("action", dict(payload, execute=True))
            await self.post("action", dict(payload, execute=True))
            send.assert_awaited_once_with("停止")
            await self.post("action", dict(payload, op="stop", nonce="sayhand-command-002"))
            close.assert_awaited_once()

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
