# ABOUTME: Exercises four-provider agreement and native Grok handover identity.
# ABOUTME: Verifies the local Grok installation coexists with an imported Claude plugin.

import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import server
from scripts.install_grok import install


class GrokIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_each_of_four_hosts_can_reach_unanimous_agreement(self):
        providers = ("codex", "claude", "agy", "grok")
        vote = dict(
            revision=1, action="agree", message="No change needed.", proposal=""
        )
        for host in providers:
            peers = [agent for agent in providers if agent != host]
            with (
                self.subTest(host=host),
                patch("dialogue.ask", return_value=vote) as ask,
            ):
                result = await server.discuss(
                    host, peers, "Select a signal.", "Idle", 5
                )
                self.assertEqual(result["status"], "your_turn")
                self.assertEqual([call.args[0] for call in ask.await_args_list], peers)
                final = await server.reply(result["id"], result["turn"], **vote)
                self.assertEqual(final["status"], "agreed")

    async def test_grok_identity_applies_only_to_an_implicit_grok_handover(self):
        implicit, explicit = str(uuid4()), str(uuid4())
        args = dict(agent="codex", repo="/repo", summary="Plan", next_steps="Test")
        with (
            patch.dict(os.environ, GROK_SESSION_ID=implicit),
            patch("server.launch") as launch,
        ):
            await server.handover(source="grok", **args)
            self.assertEqual(launch.call_args.kwargs["source_session"], implicit)
            await server.handover(source="grok", source_session=explicit, **args)
            self.assertEqual(launch.call_args.kwargs["source_session"], explicit)
            with self.assertRaisesRegex(ValueError, "source session UUID"):
                await server.handover(source="claude", **args)

    def test_local_plugin_is_distinct_and_preserves_unmanaged_files(self):
        with TemporaryDirectory() as temp:
            root = Path(temp) / "local"
            plugin = root / "agentelier-grok"
            other = root / "agentelier"
            other.mkdir(parents=True)
            install(root)
            install(root)
            manifest = json.loads((plugin / ".cursor-plugin/plugin.json").read_text())
            self.assertEqual(manifest["name"], plugin.name)
            self.assertTrue((plugin / manifest["hooks"]).is_file())
            self.assertTrue((plugin / manifest["logo"]).is_file())
            self.assertTrue((plugin / "README.md").is_file())
            self.assertFalse((plugin / ".claude-plugin").exists())
            self.assertTrue((plugin / "server.py.lock").is_file())
            note = plugin / "local.md"
            note.write_text("Personal note")
            for uninstall in (False, True):
                with self.assertRaisesRegex(ValueError, "Unmanaged or changed"):
                    install(root, uninstall=uninstall)
                self.assertEqual(note.read_text(), "Personal note")
            note.unlink()
            install(root, uninstall=True)
            self.assertTrue(other.is_dir())
            self.assertFalse(plugin.exists())
