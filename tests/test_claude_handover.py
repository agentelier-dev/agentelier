# ABOUTME: Exercises Claude's native handover hook and the MCP session selection rules.
# ABOUTME: Verifies the server cannot silently reuse the UUID of an earlier conversation.

import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4

import server


class ClaudeHandoverTests(unittest.IsolatedAsyncioTestCase):
    def hook(self, session, **kwargs):
        path = Path(server.__file__).parent / ".claude-plugin/session.py"
        result = subprocess.run(
            [sys.executable, path],
            input=json.dumps(
                {
                    "hook_event_name": "PreToolUse",
                    "tool_name": "mcp__plugin_agentelier_relay__handover",
                    "session_id": session,
                    "tool_input": kwargs,
                }
            ),
            text=True,
            capture_output=True,
            check=True,
        )
        return json.loads(result.stdout)

    async def test_session_is_resolved_for_each_call(self):
        old, current = str(uuid4()), str(uuid4())
        args = dict(
            source="claude",
            agent="codex",
            summary="Brief",
            next_steps="Wait",
            repo="/tmp",
        )
        with (
            patch.dict(os.environ, CLAUDE_CODE_SESSION_ID=old),
            patch.object(server, "launch") as launch,
        ):
            with self.assertRaises(ValueError):
                await server.handover(**args)
            launch.assert_not_called()
            result = self.hook(current, **args)["hookSpecificOutput"]
            self.assertNotIn("permissionDecision", result)
            self.assertEqual(
                result["updatedInput"], {**args, "source_session": current}
            )
            await server.handover(**result["updatedInput"])
            self.assertEqual(launch.call_args.kwargs["source_session"], current)
            self.assertEqual(self.hook(current, source_session=old, **args), {})
            self.assertEqual(self.hook("bad", **args), {})

    async def test_handover_enforces_compact_limits_before_launch(self):
        args = dict(
            source="claude",
            source_session=str(uuid4()),
            agent="codex",
            summary="Brief",
            next_steps="Wait",
            repo="/tmp",
        )
        with patch.object(server, "launch") as launch:
            for changes in (
                dict(summary="x" * 1201),
                dict(next_steps="x" * 601),
                dict(highlights=[server.Highlight(role="user", number=1)] * 5),
            ):
                with self.assertRaises(ValueError):
                    await server.handover(**{**args, **changes})
            launch.assert_not_called()
