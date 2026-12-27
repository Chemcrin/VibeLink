"""Offline tests. No real desktop automation, model, microphone or credentials."""

import asyncio
import hashlib
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
import sayhand
import setup_sayhand as setup


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "extensions" / "SayHand"
        self.data = io.BytesIO()
        with zipfile.ZipFile(self.data, "w") as z:
            for name in setup.FILES:
                z.writestr(f"{setup.PACKAGE}/{name}", name)
            z.writestr("../outside", "unexpected")
        self.data.seek(0)
        self.data.geturl = lambda: setup.URL

    def test_installs_known_files_only_and_preserves_settings(self):
        with (patch.object(setup, "urlopen", return_value=self.data) as download,
              patch.object(setup, "DIGEST", hashlib.sha256(self.data.getvalue()).hexdigest()),
              patch.object(setup, "BINARY", hashlib.sha256(b"sayhand.exe").hexdigest())):
            setup.install(self.home, lambda _: None)
            self.assertEqual({p.name for p in self.home.iterdir()}, set(setup.FILES))
            self.assertFalse((self.home.parent / "outside").exists())
            config = self.home / "settings.toml"
            config.write_text('[provider.openai]\nlive="enabled"')
            setup.install(self.home)
            download.assert_called_once()
            with self.assertRaises(ValueError):
                sayhand.check_settings(self.home)
            config.write_text("[session]\nask_first=false")
            with self.assertRaises(ValueError):
                sayhand.check_settings(self.home)
            (self.home / "sayhand.exe").write_bytes(b"modified")
            with self.assertRaises(ValueError):
                setup.verify(self.home)

    def test_invalid_download_leaves_no_installation(self):
        with patch.object(setup, "urlopen", return_value=self.data), self.assertRaises(ValueError):
            setup.install(self.home, lambda _: None)
        self.assertFalse(self.home.exists())
        self.assertEqual(list(self.home.parent.iterdir()), [])

    def test_no_overwrite(self):
        self.home.mkdir(parents=True)
        with patch.object(setup, "urlopen") as download, self.assertRaises(ValueError):
            setup.install(self.home)
        download.assert_not_called()


class SessionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.hand = sayhand.SayHand(Mock(), self.home)
        self.proc = Mock(pid=42, returncode=None, stdout=asyncio.StreamReader(), wait=AsyncMock())
        self.proc.stdin.drain = AsyncMock()
        self.data = dict(op="send", text="打开\n记事本", session="", start=True, execute=True)

    async def asyncTearDown(self):
        await self.hand.close()

    async def test_consent_and_lifecycle(self):
        h = self.hand
        for fields in [dict(execute=False), dict(start=False), dict(session="expired"),
                       dict(text="嗯，确认！"), dict(files=["x"]), dict(text="x"*2001)]:
            with self.assertRaises(ValueError):
                await h.action({**self.data, **fields})
        logs = self.home / "logs"
        logs.mkdir()
        path = logs / "run-20261227-020000-42.jsonl"
        path.write_bytes(b'{"ev":"session_open"}\n')
        with (patch.object(sayhand, "check_settings"),
              patch.object(asyncio, "create_subprocess_exec", return_value=self.proc) as create,
              patch.object(sayhand.subprocess, "CREATE_NO_WINDOW", 0, create=True)):
            await h.action(self.data)
        self.assertEqual(create.call_args.args[1:], ("run", "--start", "--execute"))
        self.proc.stdin.write.assert_called_once_with("打开 记事本\n".encode())
        self.assertTrue(h.session)
        with self.assertRaises(ValueError):
            await h.action(self.data)
        self.proc.stdout.feed_data("其他输出\n→ 回复：已打开\n".encode())
        await asyncio.sleep(0)
        self.assertEqual(h.log[-1]["text"], "已打开")
        h.event(dict(ev="confirm_asked"))
        with self.assertRaises(ValueError):
            await h.action({**self.data, "session": h.session})
        answer = dict(op="answer", session=h.session, yes=False, confirmation=h.confirmation)
        await h.action(answer)
        self.proc.stdin.write.assert_called_with("不要\n".encode())
        with self.assertRaises(ValueError):
            await h.action(answer)
        h.event(dict(ev="takeover"))
        await h.action(dict(op="resume", session=h.session))
        self.proc.stdin.write.assert_called_with("继续\n".encode())
        h.last_poll -= 61
        await asyncio.wait_for(h.watcher, 2)
        self.proc.terminate.assert_called_once()
        self.assertFalse(h.session)
        await h.close(clear=True)
        self.assertFalse(h.log)

    async def test_broken_session_does_not_restart(self):
        h = self.hand
        h.proc = self.proc
        h.session = "open"
        self.proc.stdin.drain.side_effect = BrokenPipeError
        with self.assertRaises(ValueError):
            await h.action({**self.data, "session": "open", "start": False})
        self.assertIsNone(h.proc)
        self.assertFalse(h.session)
