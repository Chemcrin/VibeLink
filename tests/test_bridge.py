"""Exercise a disposable loopback-only bridge without any phone, API or real clipboard."""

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

    def test_focus_guard(self):
        with (
            patch.object(bridge, "target", return_value=(1, "fixture")),
            patch.object(bridge, "win32clipboard") as cb,
        ):
            with self.assertRaises(ValueError):
                bridge.paste("test", None, "2")
            cb.OpenClipboard.assert_not_called()
