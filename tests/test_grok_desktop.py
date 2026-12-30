# ABOUTME: Exercises Grok Build launch requests against stubbed native commands.
# ABOUTME: Checks packet privacy, workspace routing and honest confirmation states.

import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from agy_desktop import state_root
from grok_desktop import open_grok
from jobs import write_json


class GrokDesktopTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.repo = self.home / "Confidential checkout"
        self.repo.mkdir()
        self.folder = state_root() / uuid4().hex
        self.folder.mkdir(mode=0o700)
        self.brief = dict(
            run_id=self.folder.name,
            workspace=str(self.repo),
            kind="handover",
            source_session=str(uuid4()),
            summary="Private material",
            highlights=[dict(text="Private messages")],
        )
        self.path = self.folder / "brief.json"
        write_json(self.path, self.brief)
        self.enterContext(patch("launchers.sys.platform", "darwin"))
        self.run = self.enterContext(patch("grok_desktop.subprocess.run"))

    async def test_native_commands_keep_checkout_and_brief_out_of_the_prompt_link(self):
        title = "Relay · Private project · Claude → Grok Build · Handover"
        with patch.dict(
            os.environ,
            VSCODE_IPC_HOOK_CLI="remote",
            DISPLAY=":4",
            USERPROFILE="local profile",
            PRIVATE_PROJECT_VALUE="private",
        ):
            result = await open_grok(self.folder.name, title=title)
        self.assertEqual(result["status"], "confirmation_required")
        self.assertEqual(result["suggested_title"], title)
        self.assertNotIn("session_id", result)
        self.assertEqual(result["workspace"], str(self.repo))
        workspace, prompt = self.run.call_args_list
        launcher, *args = workspace.args[0]
        self.assertEqual(args, ["--classic", "--new-window", str(self.repo)])
        for request in (workspace, prompt):
            env = request.kwargs["env"]
            self.assertNotIn("VSCODE_IPC_HOOK_CLI", env)
            self.assertNotIn("PRIVATE_PROJECT_VALUE", env)
            self.assertEqual(env["DISPLAY"], ":4")
            self.assertEqual(env["USERPROFILE"], "local profile")
            self.assertIn("PATH", env)
        app = Path(launcher).parents[4]
        self.assertEqual(app.name, "Grok Build.app")
        self.assertEqual(prompt.args[0][:-1], ["/usr/bin/open", "-a", str(app)])
        url = urlsplit(prompt.args[0][-1])
        self.assertEqual(url.scheme, "cursor")
        self.assertEqual(url.netloc, "anysphere.cursor-deeplink")
        self.assertEqual(url.path, "/prompt")
        self.assertEqual(parse_qs(url.query), {"text": [result["prompt"]]})
        text = result["prompt"]
        self.assertTrue(text.startswith("Relay · Grok Build · Handover"))
        self.assertIn("relay_context", text)
        self.assertIn(f'run_id "{self.folder.name}", section "brief"', text)
        for value in (str(self.repo), self.brief["source_session"], "Private"):
            self.assertNotIn(value, text)

    async def test_worker_review_is_a_separate_chat(self):
        write_json(self.path, dict(self.brief, kind="worktree review"))
        result = await open_grok(self.folder.name)
        self.assertIn("Worker review", result["prompt"])
        self.assertEqual(result["status"], "confirmation_required")
        self.assertNotIn("session_id", result)

    async def test_missing_app_or_rejected_link_returns_manual_prompt(self):
        self.run.side_effect = FileNotFoundError()
        result = await open_grok(self.folder.name)
        self.assertEqual(result["status"], "unavailable")
        self.assertIn(self.folder.name, result["prompt"])
        self.run.assert_called_once()
        self.run.side_effect = [None, subprocess.CalledProcessError(1, "open")]
        result = await open_grok(self.folder.name)
        self.assertEqual(result["status"], "unavailable")
        self.assertNotIn("session_id", result)

    async def test_timeout_does_not_retry_the_link(self):
        self.run.side_effect = [None, subprocess.TimeoutExpired("open", 20)]
        result = await open_grok(self.folder.name)
        self.assertEqual(result["status"], "uncertain")
        self.assertEqual(self.run.call_count, 2)

    async def test_only_the_requested_private_packet_can_launch(self):
        with self.assertRaises(ValueError):
            await open_grok("../outside")
        write_json(self.path, dict(self.brief, run_id=uuid4().hex))
        with self.assertRaises(ValueError):
            await open_grok(self.folder.name)
        if os.name == "nt":
            self.run.assert_not_called()
            return
        self.path.chmod(0o644)
        with self.assertRaises(PermissionError):
            await open_grok(self.folder.name)
        self.run.assert_not_called()
