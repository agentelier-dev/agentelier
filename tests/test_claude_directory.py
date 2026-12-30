"""Check the staged directory edition in a fresh process with no provider credentials."""

import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from scripts.claude_directory import process_env
from scripts.package_claude import stage


class ClaudeDirectoryTests(unittest.IsolatedAsyncioTestCase):
    def test_child_settings_keep_profiles_without_forwarding_project_variables(self):
        with patch.dict(
            os.environ,
            clear=True,
            PATH="local tools",
            CODEX_HOME="local profile",
            COPILOT_HOME="local copilot",
            GH_CONFIG_DIR="local GitHub profile",
            AGENTELIER_GROK_APP="custom launcher",
            GIT_WORK_TREE="wrong checkout",
            PRIVATE_PROJECT_VALUE="private",
        ):
            settings = {
                "PATH": "local tools",
                "CODEX_HOME": "local profile",
                "COPILOT_HOME": "local copilot",
            }
            self.assertEqual(process_env.app_environment(), settings)
            self.assertEqual(
                process_env.job_environment(),
                {
                    **settings,
                    "GH_CONFIG_DIR": "local GitHub profile",
                    "AGENTELIER_GROK_APP": "custom launcher",
                },
            )
            self.assertEqual(
                process_env.agent_environment(),
                {**settings, "AGENT_RELAY_CHILD": "1"},
            )

    async def test_directory_handover_uses_only_explicit_inputs(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        target = home / "claude package"
        stage(target)
        self.assertFalse((target / "history.py").exists())
        self.assertFalse((target / ".claude-plugin/session.py").exists())
        self.assertFalse((target / "hooks").exists())
        self.assertFalse((target / "com.github.copilot").exists())
        with self.assertRaises(FileExistsError):
            stage(target)
        # A stale reader left by an earlier install must never be imported.
        (target / "history.py").write_text(
            "raise RuntimeError('transcript reader loaded')"
        )
        source_session = str(uuid4())
        repo = home / "sample"
        repo.mkdir()
        (repo / "private.txt").write_text("private work in progress")
        params = StdioServerParameters(
            command=sys.executable,
            args=["-X", "utf8", str(target / "directory.py")],
            cwd=target,
            env={
                "HOME": str(home),
                "USERPROFILE": str(home),
                "PATH": os.environ["PATH"],
                "CLAUDE_CODE_SESSION_ID": str(uuid4()),
            },
        )
        async with stdio_client(params) as io, ClientSession(*io) as session:
            await session.initialize()
            tools = {item.name: item for item in (await session.list_tools()).tools}
            self.assertEqual(len(tools), 10)
            self.assertTrue(all(item.annotations.title for item in tools.values()))
            self.assertNotIn("highlights", tools["handover"].inputSchema["properties"])
            self.assertIn("source_session", tools["handover"].inputSchema["required"])
            self.assertIn(
                "copilot", tools["handover"].inputSchema["properties"]["agent"]["enum"]
            )
            args = dict(
                agent="codex",
                repo=str(repo),
                source_session=source_session,
                summary="Keep pending drafts.",
                next_steps="Test recovery.",
            )

            async def call(tool, **kw):
                result = await session.call_tool(tool, kw)
                self.assertFalse(result.isError, result.content)
                return json.loads(result.content[0].text)

            self.assertTrue(
                (
                    await session.call_tool(
                        "prepare_handover", {**args, "source_session": "bad"}
                    )
                ).isError
            )
            job = await call("prepare_handover", **args)
            job = await call("check", run_id=job["id"], wait_seconds=15)
            self.assertEqual(job["status"], "prepared", job)
            self.assertFalse(job["desktop_requested"])
            folder = home / ".local/state/agent-relay" / job["id"]
            self.assertFalse((folder / "history.json").exists())
            self.assertFalse((folder / "changes.patch").exists())
            brief = json.loads(
                (await call("relay_context", run_id=job["id"]))["content"]
            )
            self.assertEqual(brief["summary"], args["summary"])
            self.assertEqual(brief["source_session"], source_session)
            self.assertEqual(
                brief["original"]["resume"],
                f"claude --desktop --resume {source_session}",
            )
            self.assertNotIn("history", brief)
            self.assertEqual(brief["highlights"], [])
            (folder / "history.json").write_text(
                '[{"role":"user","text":"Earlier message"}]'
            )
            for section in (
                "history",
                "message-1",
                "brief",
                "context",
                "report",
                "test-13",
            ):
                with self.subTest(section=section):
                    result = await session.call_tool(
                        "relay_context", {"run_id": job["id"], "section": section}
                    )
                    self.assertTrue(result.isError)
