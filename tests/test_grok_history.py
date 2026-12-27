# ABOUTME: Exercises Grok Build handover history using local synthetic transcripts.
# ABOUTME: Verifies the two native formats, session scope and desktop hook isolation.

import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import quote
from uuid import uuid4

from history import export_history, grok_is_desktop


class GrokHistoryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.repo = self.home / "Project (ø)"
        self.repo.mkdir()
        self.session = str(uuid4())
        self.enterContext(patch("history.Path.home", return_value=self.home))
        self.enterContext(patch.dict(os.environ, GROK_HOME="", CURSOR_DATA_DIR=""))

    def event(self, kind, text, *, block=None, **meta):
        return {
            "method": "session/update",
            "params": {
                "sessionId": self.session,
                "update": {
                    "sessionUpdate": kind,
                    "_meta": meta,
                    "content": {"type": "text", "text": text, "_meta": block},
                },
            },
        }

    def write(self, path, *events):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(map(json.dumps, events)), encoding="utf-8")
        return path

    def tui(self, *events):
        path = self.home / ".grok/sessions" / quote(str(self.repo), safe="")
        return self.write(path / self.session / "updates.jsonl", *events)

    async def test_tui_merges_chunks_and_exports_only_visible_text(self):
        self.tui(
            self.event("user_message_chunk", "Q", promptIndex=0),
            self.event("user_message_chunk", "?", promptIndex=0),
            self.event("agent_thought_chunk", "private"),
            self.event("agent_message_chunk", "My"),
            self.event("agent_message_chunk", " "),
            self.event("agent_message_chunk", "answer"),
            self.event("tool_call", "private"),
            self.event("tool_call_update", "private"),
            self.event("user_message_chunk", "private", hostTurn=True),
            self.event("user_message_chunk", "private", hideFromScrollback=True),
            self.event("user_message_chunk", "private", block={"bash_command": "cmd"}),
            self.event(
                "user_message_chunk",
                "private",
                promptIndex=1,
                block={"displayText": "/plan", "displayAsSkill": True},
            ),
            self.event("user_message_chunk", "private expansion", promptIndex=1),
            self.event("agent_message_chunk", "Done."),
        )
        self.assertFalse(grok_is_desktop(self.session, self.repo))
        self.assertEqual(
            await export_history("grok", self.session, self.repo),
            [
                {"role": "user", "text": "Q?"},
                {"role": "assistant", "text": "My answer"},
                {"role": "user", "text": "/plan"},
                {"role": "assistant", "text": "Done."},
            ],
        )

    async def test_tui_discards_rewound_branch_and_uses_display_prompts(self):
        self.tui(
            self.event("user_message_chunk", "Initial", promptIndex=0),
            self.event("agent_message_chunk", "Yes"),
            self.event("user_message_chunk", "discarded", promptIndex=1),
            self.event("agent_message_chunk", "discarded"),
            {
                "method": "_x.ai/session/update",
                "params": {
                    "sessionId": self.session,
                    "update": {
                        "sessionUpdate": "rewind_marker",
                        "target_prompt_index": 1,
                    },
                },
            },
            self.event(
                "user_message_chunk",
                "private",
                promptIndex=1,
                block={"combinedDisplayTexts": ["A", "B"]},
            ),
            self.event(
                "user_message_chunk",
                "private",
                interjection=True,
                block={"displayText": "Wait"},
            ),
        )
        self.assertEqual(
            await export_history("grok", self.session, self.repo),
            [
                {"role": "user", "text": "Initial"},
                {"role": "assistant", "text": "Yes"},
                {"role": "user", "text": "A"},
                {"role": "user", "text": "B"},
                {"role": "user", "text": "Wait"},
            ],
        )

    async def test_tui_validates_session_workspace_and_symlinks(self):
        event = self.event("user_message_chunk", "Question")
        path = self.tui(event)
        with self.assertRaisesRegex(ValueError, "No visible"):
            await export_history("grok", self.session, self.home)
        with self.assertRaisesRegex(ValueError, "UUID"):
            await export_history("grok", "../" + self.session, self.repo)
        event["params"]["sessionId"] = str(uuid4())
        self.tui(event)
        with self.assertRaisesRegex(ValueError, "different session"):
            await export_history("grok", self.session, self.repo)
        path.symlink_to(path.rename(path.with_suffix(".other")))
        with self.assertRaisesRegex(ValueError, "No visible"):
            await export_history("grok", self.session, self.repo)

    async def test_tui_excludes_subagent_and_hidden_sessions_but_accepts_workers(self):
        path = self.tui(self.event("user_message_chunk", "Question"))
        info = {"id": self.session, "cwd": str(self.repo)}
        summary = path.with_name("summary.json")
        for flags in ({"session_kind": "subagent_fork"}, {"hidden": True}):
            self.write(summary, {"info": info, **flags})
            with self.assertRaisesRegex(ValueError, "visible"):
                await export_history("grok", self.session, self.repo)
        self.write(summary, {"info": dict(info, cwd=str(self.home))})
        with self.assertRaisesRegex(ValueError, "workspace"):
            await export_history("grok", self.session, self.repo)
        self.write(summary, {"info": info, "session_kind": "headless"})
        self.assertEqual(
            await export_history("grok", self.session, self.repo),
            [{"role": "user", "text": "Question"}],
        )

    async def test_tui_uses_cwd_marker_for_long_worktree_paths(self):
        root = self.home / "custom-grok"
        repo = self.repo / ("a" * 150) / ("b" * 150)
        repo.mkdir(parents=True)
        folder = root / "sessions/short-hash"
        self.write(
            folder / self.session / "updates.jsonl",
            self.event("user_message_chunk", "Question"),
        )
        marker = folder / ".cwd"
        with patch.dict(os.environ, GROK_HOME=str(root)):
            marker.write_text(str(self.repo))
            with self.assertRaisesRegex(ValueError, "No visible"):
                await export_history("grok", self.session, repo)
            marker.write_text(str(repo))
            self.assertEqual(
                await export_history("grok", self.session, repo),
                [{"role": "user", "text": "Question"}],
            )

    async def test_desktop_discards_thinking_tools_and_non_user_metadata(self):
        project = re.sub(r"[^a-zA-Z0-9]+", "-", str(self.repo)).strip("-")
        path = self.home / ".cursor/projects" / project / "agent-transcripts"
        self.write(
            path / self.session / f"{self.session}.jsonl",
            {
                "role": "user",
                "message": {
                    "content": [
                        {
                            "type": "text",
                            "text": "<timestamp>private</timestamp>\n"
                            "<message_address>t0u</message_address>\n"
                            "<user_query>\n2 < 3?\n</user_query>",
                        },
                        {"type": "tool_result", "text": "private"},
                        {"type": "text", "text": "private"},
                    ]
                },
            },
            {
                "role": "assistant",
                "message": {
                    "content": [
                        {"type": "thinking", "text": "private"},
                        {"type": "tool_use", "text": "private"},
                        {"type": "tool_result", "text": "private"},
                        {"type": "text", "text": "Yes."},
                    ]
                },
            },
            {
                "role": "assistant",
                "message": {
                    "content": [
                        {
                            "type": "tool_use",
                            "name": "lookup",
                            "input": {"text": "private"},
                        },
                    ]
                },
            },
            {"type": "turn_ended"},
        )
        self.assertTrue(grok_is_desktop(self.session, self.repo))
        self.assertFalse(grok_is_desktop(self.session, self.home))
        self.assertEqual(
            await export_history("grok", self.session, self.repo),
            [{"role": "user", "text": "2 < 3?"}, {"role": "assistant", "text": "Yes."}],
        )
        self.tui(self.event("user_message_chunk", "Other session"))
        with self.assertRaisesRegex(ValueError, "Both Grok"):
            await export_history("grok", self.session, self.repo)


class DesktopHookTests(unittest.TestCase):
    def test_only_fills_implicit_grok_handover_identity_and_no_permissions(self):
        session = str(uuid4())
        args = {
            "source": "grok",
            "agent": "codex",
            "repo": "/repo",
            "summary": "Ready",
            "next_steps": "Test",
        }
        event = {
            "hook_event_name": "preToolUse",
            "tool_name": "MCP:handover",
            "conversation_id": session,
            "session_id": str(uuid4()),
            "tool_input": args,
        }
        hook = (
            Path(__file__).resolve().parents[1]
            / "plugins/agentelier/grok/desktop_hook.py"
        )

        def run(**changes):
            result = subprocess.run(
                [sys.executable, str(hook)],
                input=json.dumps({**event, **changes}),
                text=True,
                capture_output=True,
                check=True,
            )
            return json.loads(result.stdout)

        self.assertEqual(run(), {"updated_input": dict(args, source_session=session)})
        self.assertEqual(run(hook_event_name="postToolUse"), {})
        self.assertEqual(run(tool_name="MCP:prepare_handover"), {})
        self.assertEqual(run(mcp_server_name="other"), {})
        self.assertEqual(run(tool_input=dict(args, source_session=str(uuid4()))), {})
        self.assertEqual(run(tool_input=dict(args, source="claude")), {})
        self.assertEqual(run(conversation_id="../invalid"), {})
