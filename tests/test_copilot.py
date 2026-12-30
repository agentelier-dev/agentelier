"""Replay Copilot's documented events and check the local handover boundary."""

import glob
import json
import os
import runpy
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import copilot
import history
import providers
import worker
from dialogue import Vote

HOOK = Path(copilot.__file__).parent / "com.github.copilot/hooks/session.py"


def stream(*items):
    return b"\n".join(json.dumps(item).encode() for item in items)


class CopilotMarketplaceTests(unittest.TestCase):
    def test_native_catalog_resolves_each_edition_at_its_packaged_version(self):
        root = Path(__file__).resolve().parents[1]
        catalog = json.loads((root / ".github/plugin/marketplace.json").read_bytes())
        self.assertEqual(catalog["name"], "agentelier")
        self.assertCountEqual(
            [entry["name"] for entry in catalog["plugins"]],
            ["agentelier", "agentelier-lead"],
        )
        for entry in catalog["plugins"]:
            with self.subTest(plugin=entry["name"]):
                folder = (root / entry["source"]).resolve()
                self.assertTrue(folder.is_relative_to(root / "plugins"))
                manifest = json.loads((folder / "plugin.json").read_bytes())
                self.assertEqual(entry["name"], manifest["name"])
                self.assertEqual(entry["version"], manifest["version"])


class CopilotTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, COPILOT_HOME=str(self.home)))
        self.tree = self.home / "Project [test]"
        self.tree.mkdir()
        self.session = str(uuid4())
        self.log = self.home / "session-state" / self.session / "events.jsonl"
        self.log.parent.mkdir(parents=True)
        self.start = dict(
            type="session.start",
            data=dict(sessionId=self.session, context={"cwd": str(self.tree)}),
        )
        self.question = dict(
            type="user.message",
            data=dict(content="Review retry.", transformedContent="hidden"),
        )
        self.answer = dict(
            type="assistant.message",
            data=dict(
                phase="final_answer",
                content="Retry is safe.",
                reasoningText="hidden",
                toolRequests=[],
            ),
        )
        self.end = dict(type="result", sessionId=self.session, exitCode=0)

    def test_hook_changes_only_omitted_root_copilot_sources(self):
        hook = runpy.run_path(str(HOOK))["handover_input"]
        args = dict(
            source="copilot", agent="codex", summary="Brief", next_steps="Verify."
        )
        event = dict(
            toolName="relay-handover", sessionId=self.session, toolArgs=json.dumps(args)
        )
        expected = {"modifiedArgs": {**args, "source_session": self.session}}
        self.assertEqual(hook(event), expected)
        self.assertEqual(
            hook(
                dict(
                    event,
                    toolName="relay-prepare_handover",
                    toolArgs={**args, "source_session": ""},
                )
            ),
            expected,
        )
        for change in (
            dict(toolName="other-relay-handover"),
            dict(agentId="nested"),
            dict(toolArgs={**args, "source_session": str(uuid4())}),
            dict(toolArgs={**args, "source": "agy"}),
        ):
            self.assertEqual(hook(dict(event, **change)), {})

    def test_peers_are_tool_free_and_return_only_a_structured_final_answer(self):
        schema = Vote.model_json_schema()
        command, data = providers._request(
            "copilot", "sensitive prompt", schema, str(self.home)
        )
        self.assertIn("--available-tools=", command)
        self.assertTrue(
            {
                "--deny-tool=read",
                "--deny-tool=write",
                "--deny-tool=shell",
                "--deny-tool=url",
                "--sync-session=off",
            }.issubset(command)
        )
        self.assertNotIn("sensitive prompt", " ".join(command))
        self.assertIn(json.dumps(schema), data)
        vote = dict(revision=1, action="agree", message="Covered.", proposal="")
        final = dict(
            self.answer, data={**self.answer["data"], "content": json.dumps(vote)}
        )
        raw = stream(
            self.start,
            self.question,
            final,
            dict(self.answer, agentId="nested"),
            self.end,
        )
        self.assertEqual(providers._result("copilot", raw), vote)
        with self.assertRaises(ValueError):
            providers._result("copilot", stream(self.start, self.answer, self.end))

    def test_reject_incomplete_failed_mixed_and_tool_turns(self):
        for events in (
            [self.answer, self.end],
            [self.start, self.answer],
            [self.start, self.answer, dict(self.end, exitCode=1)],
            [self.start, self.answer, dict(self.end, sessionId=str(uuid4()))],
            [self.start, self.answer, {"type": "session.error"}, self.end],
            [self.start, self.start, self.answer, self.end],
            [self.start, dict(self.answer, checkpoint=True), self.end],
            [self.start, dict(self.answer, agentId="nested"), self.end],
            [
                self.start,
                dict(
                    self.answer,
                    data={**self.answer["data"], "toolRequests": [{"name": "view"}]},
                ),
                self.end,
            ],
        ):
            with self.subTest(events=events), self.assertRaises(ValueError):
                copilot.result(stream(*events))

    async def test_peer_uses_local_profile_without_project_or_provider_overrides(self):
        with (
            patch.dict(
                os.environ,
                clear=True,
                PATH="local tools",
                COPILOT_HOME=str(self.home),
                GH_CONFIG_DIR="local GitHub profile",
                COPILOT_PROVIDER_BASE_URL="https://example.invalid",
                PRIVATE_PROJECT_VALUE="private",
                GROK_HOME="unrelated profile",
            ),
            patch("providers.spawn", side_effect=FileNotFoundError) as launch,
        ):
            with self.assertRaises(providers.ProviderError):
                await providers.ask(
                    "copilot", "Review retry.", Vote.model_json_schema()
                )
            settings = launch.call_args.kwargs["env"]
            self.assertEqual(settings["PATH"], "local tools")
            self.assertEqual(settings["COPILOT_HOME"], str(self.home))
            self.assertEqual(settings["GH_CONFIG_DIR"], "local GitHub profile")
            self.assertEqual(settings["AGENT_RELAY_CHILD"], "1")
            self.assertNotIn("PRIVATE_PROJECT_VALUE", settings)
            self.assertNotIn("COPILOT_PROVIDER_BASE_URL", settings)
            self.assertNotIn("GROK_HOME", settings)

    async def test_only_checkout_edits_are_allowed_and_the_log_has_no_private_fields(
        self,
    ):
        title = "Relay · Store · Claude → Copilot · Worker"
        raw = stream(self.start, self.question, self.answer, self.end)
        spawn = worker.spawn

        async def substitute(name, *args, **kwargs):
            self.assertEqual(name, "copilot")
            self.assertEqual(args[args.index("--name") + 1], title)
            self.assertTrue(
                {
                    "--deny-tool=shell",
                    "--deny-tool=url",
                    "--disallow-temp-dir",
                    "apply_patch",
                    "edit",
                    "create",
                }.issubset(args)
            )
            self.assertEqual(
                [arg for arg in args if arg.startswith("--allow")],
                [f"--allow-tool=write({glob.escape(self.tree.as_posix())}/**)"],
            )
            self.assertEqual(kwargs["env"]["COPILOT_ALLOW_ALL"], "false")
            self.assertEqual(kwargs["env"]["COPILOT_PLUGIN_DIR_ONLY"], "true")
            self.assertEqual(kwargs["env"]["COPILOT_HOME"], str(self.home))
            self.assertFalse("PRIVATE_PROJECT_VALUE" in kwargs["env"])
            self.assertNotIn("sensitive prompt", " ".join(args))
            return await spawn(
                sys.executable,
                "-c",
                "import sys; assert sys.stdin.read()=='sensitive prompt'; print(sys.argv[1])",
                raw.decode(),
                **kwargs,
            )

        with (
            patch.dict(
                os.environ, COPILOT_ALLOW_ALL="true", PRIVATE_PROJECT_VALUE="private"
            ),
            patch("worker.spawn", side_effect=substitute),
        ):
            reply = await worker.run_agent(
                "copilot",
                self.tree,
                "sensitive prompt",
                self.home,
                [["npm", "run", "check"]],
                title=title,
            )
        self.assertEqual(reply, (self.session, "Retry is safe."))
        self.assertEqual(
            json.loads((self.home / "worker.jsonl").read_bytes()),
            dict(sessionId=self.session, report=reply[1]),
        )

    async def test_visible_history_drops_context_tools_injections_and_replays(self):
        self.log.write_bytes(
            stream(
                self.start,
                self.question,
                *[
                    dict(self.question, data={"content": "hidden", **marker})
                    for marker in (
                        {"source": "skill-demo"},
                        {"agentAuthored": True},
                        {"isAutopilotContinuation": True},
                    )
                ],
                dict(type="tool.execution_complete", data={"result": "hidden"}),
                dict(
                    type="assistant.message",
                    data={"content": "hidden", "phase": "commentary"},
                ),
                self.answer,
                dict(self.answer, checkpoint=True),
                dict(self.answer, agentId="nested"),
            )
        )
        self.assertEqual(
            await history.export_history("copilot", self.session, self.tree),
            [
                {"role": "user", "text": "Review retry."},
                {"role": "assistant", "text": "Retry is safe."},
            ],
        )

    async def test_history_needs_a_matching_header_workspace_and_regular_path(self):
        for events in (
            [self.question],
            [
                self.start,
                dict(type="session.resume", data={"context": {"cwd": str(self.home)}}),
                self.question,
            ],
            [
                dict(
                    self.start, data={**self.start["data"], "sessionId": str(uuid4())}
                ),
                self.question,
            ],
        ):
            self.log.write_bytes(stream(*events))
            with self.assertRaises(ValueError):
                await history.export_history("copilot", self.session, self.tree)
        self.log.write_bytes(stream(self.start, self.question))
        with self.assertRaises(ValueError):
            await history.export_history("copilot", self.session, self.log.parent)
        if os.name != "nt":
            other = self.log.rename(self.home / "another-log")
            self.log.symlink_to(other)
            with self.assertRaises(ValueError):
                await history.export_history("copilot", self.session, self.tree)
