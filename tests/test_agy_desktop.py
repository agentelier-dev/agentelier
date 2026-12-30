# ABOUTME: Exercises the local Antigravity transport without opening any app.
# ABOUTME: Verifies packet privacy, duplicate suppression and uncertain delivery.

import asyncio
import json
import socketserver
import sys
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import agy_desktop as desktop
from sidecars.relay import listen


@unittest.skipIf(sys.platform == "win32", "Unix socket transport")
class DesktopTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory(dir="/tmp"))
        self.enterContext(patch.object(Path, "home", return_value=Path(home)))
        self.open = self.enterContext(patch("asyncio.create_subprocess_exec"))
        self.post = self.enterContext(patch("subprocess.run"))
        self.root = desktop.state_root()
        self.packet_id = uuid4().hex
        self.directory = self.root / self.packet_id
        self.directory.mkdir(mode=0o700)
        self.packet = self.directory / "desktop.json"
        self.packet.write_text(
            json.dumps({"prompt": "Look up packet", "target": "agy"})
        )
        self.packet.chmod(0o600)

    def serve(self, handler=listen.Request):
        path = self.root / desktop.SOCKET_NAME
        server = self.enterContext(
            socketserver.ThreadingUnixStreamServer(str(path), handler)
        )
        path.chmod(0o600)
        thread = threading.Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    async def test_native_receipt_and_duplicate_suppression(self):
        self.serve()
        session_id = str(uuid4())
        self.post.return_value.stdout = json.dumps(
            {"response": {"newConversation": {"conversationId": session_id}}}
        )
        expected = {"status": "spawned", "session_id": session_id}
        self.assertEqual(await desktop.open_agy(self.packet_id), expected)
        self.assertEqual(await desktop.open_agy(self.packet_id), expected)
        self.open.assert_not_called()
        self.post.assert_called_once()
        self.assertEqual(
            self.post.call_args.args[0],
            ["agentapi", "new-conversation", "--model=flash", "--", "Look up packet"],
        )
        self.assertEqual(
            (self.directory / "agy-receipt.json").stat().st_mode & 0o777, 0o600
        )

    async def test_native_title_is_one_argument_before_the_prompt(self):
        self.serve()
        title = 'Moon Ferry • Claude → AGY "review" --model=pro'
        self.packet.write_text(json.dumps({"prompt": "Look up packet", "title": title}))
        session_id = str(uuid4())
        self.post.return_value.stdout = json.dumps(
            {"response": {"newConversation": {"conversationId": session_id}}}
        )
        self.assertEqual(
            await desktop.open_agy(self.packet_id),
            {"status": "spawned", "session_id": session_id},
        )
        self.assertEqual(
            self.post.call_args.args[0],
            [
                "agentapi",
                "new-conversation",
                "--model=flash",
                f"--title={title}",
                "--",
                "Look up packet",
            ],
        )

    async def test_invalid_title_leaves_no_launch_reservation(self):
        self.serve()
        for title in ({"name": "Moon Ferry"}, "Moon\x00Ferry", "Moon\nFerry"):
            self.packet.write_text(json.dumps({"prompt": "Lookup", "title": title}))
            self.assertEqual(
                (await desktop.open_agy(self.packet_id))["status"], "invalid"
            )
        self.post.assert_not_called()
        self.assertFalse((self.directory / "agy-receipt.json").exists())

    async def test_concurrent_client_and_dispatch_wait_for_same_launch(self):
        started = threading.Event()
        finish = threading.Event()
        expected = {"status": "spawned", "session_id": str(uuid4())}

        def delayed(prompt, title):
            started.set()
            finish.wait(timeout=2)
            return expected

        with patch.object(listen, "launch", side_effect=delayed) as launch:
            first = asyncio.create_task(
                asyncio.to_thread(listen.dispatch, self.packet_id)
            )
            self.assertTrue(await asyncio.to_thread(started.wait, 1))
            client = asyncio.create_task(desktop.open_agy(self.packet_id))
            duplicate = asyncio.create_task(
                asyncio.to_thread(listen.dispatch, self.packet_id)
            )
            try:
                done, _ = await asyncio.wait({client, duplicate}, timeout=0.1)
                self.assertFalse(done)
            finally:
                finish.set()
            self.assertEqual(
                await asyncio.gather(first, client, duplicate), [expected] * 3
            )
            launch.assert_called_once()
        self.open.assert_not_called()

    async def test_lost_ack_recovers_durable_session(self):
        class NoReply(listen.Request):
            def handle(self):
                listen.dispatch(self.rfile.readline().strip().decode())

        self.serve(NoReply)
        expected = {"status": "spawned", "session_id": str(uuid4())}
        with patch.object(listen, "launch", return_value=expected) as launch:
            self.assertEqual(await desktop.open_agy(self.packet_id), expected)
            launch.assert_called_once()

    async def test_missing_agentapi_allows_retry(self):
        self.serve()
        session_id = str(uuid4())
        self.post.side_effect = [
            FileNotFoundError(),
            subprocess.CompletedProcess(
                ["agentapi"],
                0,
                stdout=json.dumps(
                    {"response": {"newConversation": {"conversationId": session_id}}}
                ),
            ),
        ]
        self.assertEqual(
            (await desktop.open_agy(self.packet_id))["status"], "unavailable"
        )
        self.assertEqual(
            (await desktop.open_agy(self.packet_id))["session_id"], session_id
        )
        self.assertEqual(self.post.call_count, 2)

    async def test_retry_confirmation_applies_only_to_an_uncertain_launch(self):
        self.serve()
        self.post.side_effect = subprocess.CalledProcessError(1, ["agentapi"])
        self.assertEqual(
            (await desktop.open_agy(self.packet_id))["status"], "uncertain"
        )
        self.assertEqual(
            (await desktop.open_agy(self.packet_id))["status"], "uncertain"
        )
        self.post.assert_called_once()
        expected = {"status": "spawned", "session_id": str(uuid4())}
        with patch.object(listen, "launch", return_value=expected) as launch:
            for _ in range(2):
                self.assertEqual(
                    await desktop.open_agy(self.packet_id, retry_confirmed=True),
                    expected,
                )
            launch.assert_called_once()

    async def test_concurrent_confirmations_cannot_retry_a_newer_ambiguous_launch(self):
        self.serve()
        (self.directory / "agy-receipt.json").touch(mode=0o600)
        self.post.side_effect = subprocess.TimeoutExpired("agentapi", 15)
        paused, resume = asyncio.Event(), asyncio.Event()
        ready = desktop._ready

        async def delay_startup(path):
            paused.set()
            await resume.wait()
            return await ready(path)

        with patch.object(desktop, "_ready", delay_startup):
            first = asyncio.create_task(
                desktop.open_agy(self.packet_id, retry_confirmed=True)
            )
            await asyncio.wait_for(paused.wait(), timeout=1)
        try:
            second = await desktop.open_agy(self.packet_id, retry_confirmed=True)
            self.assertEqual(second["status"], "uncertain")
        finally:
            resume.set()
        self.assertEqual((await first)["status"], "uncertain")
        self.post.assert_called_once()

    async def test_retry_during_active_launch_times_out_without_clearing_it(self):
        receipt = self.directory / "agy-receipt.json"
        receipt.touch(mode=0o600)
        with (
            desktop.launch_lock(self.directory, 0),
            patch.object(desktop, "RESPONSE_SECONDS", 0.05),
        ):
            result = await desktop.open_agy(self.packet_id, retry_confirmed=True)
        self.assertEqual(result["status"], "uncertain")
        self.assertTrue(receipt.exists())
        self.open.assert_not_called()
        self.post.assert_not_called()

    async def test_uncertain_delivery_does_not_launch_twice(self):
        self.serve()
        self.post.side_effect = subprocess.TimeoutExpired("agentapi", 15)
        responses = await asyncio.gather(
            *(desktop.open_agy(self.packet_id) for _ in range(2))
        )
        self.assertEqual([r["status"] for r in responses], ["uncertain", "uncertain"])
        self.post.assert_called_once()

    async def test_no_session_id_is_uncertain(self):
        self.serve()
        self.post.return_value.stdout = json.dumps(
            {"response": {"newConversation": {}}}
        )
        self.assertEqual(
            (await desktop.open_agy(self.packet_id))["status"], "uncertain"
        )
        self.assertEqual(
            (await desktop.open_agy(self.packet_id))["status"], "uncertain"
        )
        self.post.assert_called_once()

    async def test_interrupted_receipt_does_not_allow_fallback(self):
        (self.directory / "agy-receipt.json").touch(mode=0o600)
        self.assertEqual(
            (await desktop.open_agy(self.packet_id))["status"], "uncertain"
        )
        self.open.assert_not_called()
        self.post.assert_not_called()

    async def test_unsafe_packets_do_not_launch(self):
        self.assertEqual((await desktop.open_agy("../outside"))["status"], "invalid")
        self.packet.chmod(0o644)
        self.assertEqual((await desktop.open_agy(self.packet_id))["status"], "invalid")
        self.open.assert_not_called()
        self.serve()
        self.packet.chmod(0o600)
        self.packet.write_text(json.dumps({"target": "claude", "prompt": "No"}))
        self.assertEqual((await desktop.open_agy(self.packet_id))["status"], "invalid")
        self.post.assert_not_called()

    async def test_startup_has_a_deadline(self):
        self.open.return_value.wait = AsyncMock(return_value=0)
        with (
            patch.object(desktop, "STARTUP_SECONDS", 0.05),
            patch("launchers.sys.platform", "darwin"),
        ):
            result = await desktop.open_agy(self.packet_id)
        self.open.assert_awaited_once()
        self.assertEqual(
            self.open.call_args.args,
            ("/usr/bin/open", "-g", "-b", "com.google.antigravity"),
        )
        self.assertEqual(result["status"], "unavailable")
        self.post.assert_not_called()
