# ABOUTME: Exercises native Antigravity handover hooks on synthetic MCP tool events.
# ABOUTME: Checks automatic session attribution without touching real chat history.

import json
import subprocess
import sys
import unittest
from pathlib import Path
from uuid import uuid4

from agy import agy_handover


class HookTests(unittest.TestCase):
    def setUp(self):
        self.session = str(uuid4())
        self.args = {
            "source": "agy",
            "target": "codex",
            "summary": "Keep this unchanged",
        }
        self.event = {
            "hookEventName": "PreToolUse",
            "conversationId": self.session,
            "toolCall": {
                "name": "call_mcp_tool",
                "args": {
                    "ServerName": "agentelier_relay",
                    "ToolName": "handover",
                    "Arguments": self.args,
                },
            },
        }

    def test_lazy_arguments_survive_session_injection(self):
        expected = {"Arguments": {**self.args, "source_session": self.session}}
        self.assertEqual(
            agy_handover.handover_input(self.event), {"overwrite": expected}
        )

    def test_eager_empty_session(self):
        self.event["toolCall"] = {
            "name": "mcp_agentelier_relay_handover",
            "args": {**self.args, "source_session": ""},
        }
        self.assertEqual(
            agy_handover.handover_input(self.event),
            {"overwrite": {"source_session": self.session}},
        )

    def test_explicit_session_and_other_calls_unchanged(self):
        call = self.event["toolCall"]
        for obj, change in (
            (self.args, {"source": "claude"}),
            (self.args, {"source_session": str(uuid4())}),
            (call["args"], {"ServerName": "other"}),
            (call["args"], {"ToolName": "delegate"}),
            (call, {"name": "mcp_other_handover"}),
            (self.event, {"hookEventName": "PostToolUse"}),
        ):
            with self.subTest(change=change):
                original = obj.copy()
                obj.update(change)
                self.assertEqual(agy_handover.handover_input(self.event), {})
                obj.clear()
                obj.update(original)

    def test_invalid_input_preserves_normal_permission_checks(self):
        hook = Path(agy_handover.__file__)
        for data in (
            "bad json",
            json.dumps({**self.event, "conversationId": "../outside"}),
        ):
            result = subprocess.run(
                [sys.executable, hook],
                text=True,
                input=data,
                capture_output=True,
                check=True,
            )
            self.assertEqual(json.loads(result.stdout), {"decision": "allow"})
