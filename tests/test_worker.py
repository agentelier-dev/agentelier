# ABOUTME: Replays native worker result events and examines the launched permission sets.
# ABOUTME: Exercises private log handling, process lifecycle and handover mode offline.

import asyncio
import fcntl
import json
import os
import stat
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import worker

SESSION = str(uuid4())
PROMPT = "Tests:\nλ with 'quotes'"
REPLY = "Task complete.\n"
CODEX = [
    {"type": "thread.started", "thread_id": SESSION},
    {
        "type": "item.completed",
        "item": {"type": "agent_message", "phase": "commentary", "text": "wait"},
    },
    {
        "type": "item.completed",
        "item": {"type": "agent_message", "phase": "final_answer", "text": REPLY},
    },
    {"type": "turn.completed"},
]
CLAUDE = {
    "type": "result",
    "subtype": "success",
    "is_error": False,
    "result": REPLY,
    "session_id": SESSION,
}
AGY = {"conversation_id": SESSION, "status": "SUCCESS", "response": REPLY}
GROK = {
    "sessionId": SESSION,
    "stopReason": "end_turn",
    "text": "Progress before a tool call.\n" + REPLY,
    "structuredOutput": {"report": REPLY},
    "thought": "private",
}
SPAWN = asyncio.create_subprocess_exec


class WorkerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.repo = Path(self.enterContext(TemporaryDirectory()))
        self.logs = self.repo / "private"
        self.tests = [["python3", "-m", "unittest"], ["bad*", "tool"], ["bad)", "arg"]]

    async def test_native_sessions_are_routed_to_worktree_and_logged_privately(self):
        cases = [
            ("codex", CODEX),
            ("claude", [{"type": "system"}, CLAUDE]),
            ("agy", [{"event": "init"}, {"event": "result", "result": AGY}]),
            ("grok", [GROK]),
        ]
        for agent, records in cases:
            output = (
                json.dumps(records[0], indent=2)
                if agent == "grok"
                else "\n".join(map(json.dumps, records))
            )
            logs = self.logs / agent

            async def substitute(name, *args, **kwargs):
                self.assertEqual(name, agent)
                self.assertNotIn(PROMPT, args)
                self.assertEqual(kwargs["cwd"], self.repo)
                self.assertTrue(kwargs["start_new_session"])
                self.assertEqual(kwargs["env"]["AGENT_RELAY_CHILD"], "1")
                return await SPAWN(
                    sys.executable,
                    "-c",
                    "import sys; print(sys.stdin.read(), file=sys.stderr, end=''); print(sys.argv[1])",
                    output,
                    **kwargs,
                )

            with (
                self.subTest(agent=agent),
                patch("worker.asyncio.create_subprocess_exec", side_effect=substitute),
            ):
                result = await worker.run_agent(
                    agent, self.repo, PROMPT, logs, self.tests
                )
                self.assertEqual(result, (SESSION, REPLY))
                saved = (logs / "worker.jsonl").read_text()
                if agent == "grok":
                    self.assertEqual(
                        json.loads(saved), {"sessionId": SESSION, "report": REPLY}
                    )
                else:
                    self.assertEqual(saved, output + "\n")
                stdin = (logs / "worker.stderr.log").read_text()
                if agent == "agy":
                    stdin = json.loads(stdin)["message"]["content"]
                self.assertEqual(stdin, PROMPT)
                for log in logs.iterdir():
                    self.assertEqual(stat.S_IMODE(log.stat().st_mode), 0o600)

    def test_worker_and_handover_permissions_differ(self):
        for agent in ("codex", "claude", "agy", "grok"):
            work, _ = worker._launch(agent, PROMPT, self.tests, False, 1200)
            seed, _ = worker._launch(agent, PROMPT, self.tests, True, 150)
            for args in (work, seed):
                self.assertTrue(
                    set(args).isdisjoint(
                        {
                            "--ephemeral",
                            "--no-session-persistence",
                            "--output-schema",
                        }
                    )
                )
                if agent == "grok":
                    schema = json.loads(args[args.index("--json-schema") + 1])
                    self.assertEqual(schema["required"], ["report"])
                    self.assertFalse(schema["additionalProperties"])
                else:
                    self.assertNotIn("--json-schema", args)
            if agent == "codex":
                self.assertIn("workspace-write", work)
                self.assertIn("read-only", seed)
                self.assertIn("shell_tool", seed)
            elif agent == "claude":
                self.assertIn("--restricted", work)
                self.assertEqual(
                    work[work.index("--allowedTools") + 1 :],
                    ["Bash(python3 -m unittest)"],
                )
                self.assertEqual(seed[seed.index("--tools") + 1], "")
                self.assertNotIn("--allowedTools", seed)
            elif agent == "grok":
                for args in (work, seed):
                    self.assertEqual(args[-1], "-p")
                    self.assertEqual(args[args.index("--sandbox") + 1], "strict")
                    self.assertEqual(
                        args[args.index("--permission-mode") + 1], "default"
                    )
                    self.assertTrue(
                        {
                            "--no-memory",
                            "--disable-web-search",
                            "--no-subagents",
                        }.issubset(args)
                    )
                    self.assertNotIn("--always-approve", args)
                self.assertEqual(seed[seed.index("--deny") + 1], "*")
                self.assertNotIn("--allow", seed)
                self.assertEqual(work[work.index("--deny") + 1], "MCPTool")
                allowed = [
                    work[i + 1] for i, arg in enumerate(work) if arg == "--allow"
                ]
                self.assertEqual(allowed, ["Edit(./**)", "Bash([p]ython3 -m unittest)"])
                self.assertIn("run_terminal_cmd", work[work.index("--tools") + 1])
                no_tests, _ = worker._launch(agent, PROMPT, [], False, 1200)
                self.assertNotIn(
                    "run_terminal_cmd", no_tests[no_tests.index("--tools") + 1]
                )
            else:
                self.assertIn("--sandbox", work)
                allowed = json.loads(work[work.index("--settings") + 1])["permissions"][
                    "allow"
                ]
                self.assertIn(r"command(regex:^python3 \-m unittest$)", allowed)
                self.assertIn(r"command(regex:^ls \-la$)", allowed)
                self.assertFalse(any("bad" in entry for entry in allowed))
                denied = json.loads(seed[seed.index("--settings") + 1])["permissions"][
                    "deny"
                ]
                self.assertTrue(
                    {"mcp(*)", "read_file(*)", "command(*)", "write_file(*)"}.issubset(
                        denied
                    )
                )

    def test_incomplete_or_failed_conversations_never_return_a_reply(self):
        cases = [
            ("codex", CODEX[:-1]),
            ("codex", CODEX[:2] + CODEX[-1:]),
            ("claude", [{**CLAUDE, "is_error": True}]),
            ("claude", [{**CLAUDE, "session_id": "invalid"}]),
            (
                "agy",
                [{"event": "result", "result": {**AGY, "finished_reason": "timeout"}}],
            ),
        ]
        for agent, events in cases:
            self.logs.write_text("\n".join(map(json.dumps, events)))
            with (
                self.subTest(agent=agent),
                self.assertRaises((worker.ProviderError, ValueError)),
            ):
                worker._result(agent, self.logs)

    async def test_grok_failure_never_persists_or_returns_the_raw_stream(self):
        for i, change in enumerate(
            (
                {"stopReason": "cancelled"},
                {"is_error": True},
                {"structuredOutput": {"report": ""}},
                {"structuredOutput": {"report": ["private"]}},
                {"structuredOutput": {}},
                {"sessionId": "invalid"},
                {"sessionId": 123},
            )
        ):

            async def substitute(*args, **kwargs):
                return await SPAWN(
                    sys.executable,
                    "-c",
                    "import sys; print(sys.argv[1])",
                    json.dumps({**GROK, **change}),
                    **kwargs,
                )

            folder = self.logs / str(i)
            with (
                self.subTest(change=change),
                patch("worker.asyncio.create_subprocess_exec", side_effect=substitute),
            ):
                with self.assertRaises(worker.ProviderError):
                    await worker.run_agent(
                        "grok", self.repo, PROMPT, folder, self.tests
                    )
                self.assertEqual((folder / "worker.jsonl").read_bytes(), b"")

    async def test_no_nested_or_unknown_provider_launch(self):
        with patch("worker.asyncio.create_subprocess_exec") as spawn:
            with (
                patch.dict(os.environ, AGENT_RELAY_CHILD="1"),
                self.assertRaises(worker.ProviderError),
            ):
                await worker.run_agent(
                    "codex", self.repo, PROMPT, self.logs, self.tests
                )
            with self.assertRaises(worker.ProviderError):
                await worker.run_agent(
                    "shell", self.repo, PROMPT, self.logs, self.tests
                )
            spawn.assert_not_called()

    async def test_normal_worker_exit_stops_remaining_group(self):
        # A dying process group can still exist but reject signal probes on macOS.
        child = """import fcntl, time
lock = open('child.lock', 'w')
fcntl.flock(lock, fcntl.LOCK_EX)
print('ready', flush=True)
time.sleep(5)"""
        helper = """import subprocess, sys
child = subprocess.Popen([sys.executable, '-c', sys.argv[2]], stdout=subprocess.PIPE)
assert child.stdout.readline()
print(sys.argv[1])"""

        async def substitute(*args, **kwargs):
            return await SPAWN(
                sys.executable, "-c", helper, json.dumps(CLAUDE), child, **kwargs
            )

        with patch("worker.asyncio.create_subprocess_exec", side_effect=substitute):
            await worker.run_agent("claude", self.repo, PROMPT, self.logs, self.tests)
        with (self.repo / "child.lock").open() as lock:
            async with asyncio.timeout(2):
                while True:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        await asyncio.sleep(0.01)

    async def test_timeout_and_cancel_stop_process(self):
        for cancel in (False, True):
            started = asyncio.Event()

            async def substitute(*args, **kwargs):
                self.child = await SPAWN(
                    sys.executable, "-c", "import time; time.sleep(20)", **kwargs
                )
                started.set()
                return self.child

            with (
                self.subTest(cancel=cancel),
                patch("worker.asyncio.create_subprocess_exec", side_effect=substitute),
                patch.object(worker, "HANDOVER_SECONDS", 0.15),
            ):
                task = asyncio.create_task(
                    worker.run_agent(
                        "claude",
                        self.repo,
                        PROMPT,
                        self.logs / str(cancel),
                        [],
                        handover=True,
                    )
                )
                await asyncio.wait_for(started.wait(), 2)
                if cancel:
                    task.cancel()
                with self.assertRaises(
                    asyncio.CancelledError if cancel else worker.ProviderError
                ):
                    await asyncio.wait_for(task, 2)
                self.assertIsNotNone(self.child.returncode)
