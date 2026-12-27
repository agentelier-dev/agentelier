# ABOUTME: Replays provider JSON envelopes through the asynchronous subprocess adapter.
# ABOUTME: Exercises cancellation, isolation and failure handling without contacting a model.

import asyncio
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import providers

SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}}
PROMPT = 'Private prompt\nwith quotes " and unicode λ'
ANSWER = {"answer": "four"}
CLAUDE = {
    "type": "result",
    "subtype": "success",
    "is_error": False,
    "structured_output": ANSWER,
}
AGY = {"status": "SUCCESS", "structured_output": ANSWER}
GROK = {
    "stopReason": "end_turn",
    "structuredOutput": ANSWER,
    "text": "Visible reply",
    "thought": "private",
}
CODEX = {
    "type": "item.completed",
    "item": {
        "type": "agent_message",
        "phase": "final_answer",
        "text": json.dumps(ANSWER),
    },
}
SPAWN = asyncio.create_subprocess_exec


def lines(*records):
    return "\n".join(map(json.dumps, records))


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def replay(self, agent, output, code=0):
        async def substitute(name, *args, **kwargs):
            self.assertEqual(agent, name)
            self.assertNotIn(PROMPT, args)
            self.assertEqual(kwargs["env"]["AGENT_RELAY_CHILD"], "1")
            directory = Path(kwargs["cwd"])
            self.assertNotEqual(directory, Path.cwd())
            if name == "codex":
                schema = Path(args[args.index("--output-schema") + 1])
                self.assertEqual(schema.parent, directory)
                self.assertEqual(json.loads(schema.read_text()), SCHEMA)
                self.assertIn("--no-subagents", args)
            else:
                self.assertEqual(
                    json.loads(args[args.index("--json-schema") + 1]), SCHEMA
                )
                if name == "agy":
                    settings = json.loads(args[args.index("--settings") + 1])
                    self.assertIn("mcp(*)", settings["permissions"]["deny"])
                elif name == "grok":
                    self.assertEqual(args[-1], "-p")
                    self.assertEqual(args[args.index("--deny") + 1], "*")
                    self.assertEqual(args[args.index("--output-format") + 1], "json")
                    self.assertNotIn("--allow", args)
                else:
                    self.assertEqual(args[args.index("--tools") + 1], "")
            return await SPAWN(
                sys.executable,
                "-c",
                "import json, sys\n"
                "data = sys.stdin.read()\n"
                "if sys.argv[1] == 'agy': data = json.loads(data)['message']['content']\n"
                "assert data == sys.argv[2]\n"
                "print(data, file=sys.stderr)\n"
                "print(sys.argv[3])\n"
                "sys.exit(int(sys.argv[4]))",
                name,
                PROMPT,
                output,
                str(code),
                **kwargs,
            )

        with patch("providers.asyncio.create_subprocess_exec", side_effect=substitute):
            return await providers.ask(agent, PROMPT, SCHEMA)

    async def test_native_results(self):
        cases = [
            ("claude", json.dumps(CLAUDE)),
            ("claude", json.dumps([{"type": "system"}, CLAUDE])),
            ("agy", lines({"event": "init"}, {"event": "result", "result": AGY})),
            ("grok", json.dumps(GROK, indent=2)),
            (
                "codex",
                lines({"type": "turn.started"}, CODEX, {"type": "turn.completed"}),
            ),
        ]
        for agent, stdout in cases:
            with self.subTest(agent=agent):
                self.assertEqual(await self.replay(agent, stdout), ANSWER)

    async def test_unfinished_and_invalid_results_are_not_answers(self):
        cases = [
            ("claude", json.dumps({**CLAUDE, "is_error": True})),
            ("claude", json.dumps({**CLAUDE, "structured_output": []})),
            ("grok", json.dumps({**GROK, "stopReason": "max_tokens"})),
            ("grok", json.dumps({**GROK, "structuredOutputError": "invalid"})),
            (
                "grok",
                json.dumps({"stopReason": "end_turn", "text": json.dumps(ANSWER)}),
            ),
            (
                "agy",
                lines(
                    {
                        "event": "result",
                        "result": {**AGY, "finished_reason": "print_timeout"},
                    }
                ),
            ),
            ("codex", lines(CODEX, {"type": "turn.failed"})),
            (
                "codex",
                lines(
                    {**CODEX, "item": {**CODEX["item"], "phase": "commentary"}},
                    {"type": "turn.completed"},
                ),
            ),
            ("codex", PROMPT),
        ]
        for agent, stdout in cases:
            with (
                self.subTest(agent=agent),
                self.assertRaises(providers.ProviderError) as caught,
            ):
                await self.replay(agent, stdout)
            self.assertNotIn(PROMPT, str(caught.exception))

    async def test_nonzero_exit_wins_over_valid_json(self):
        with self.assertRaises(providers.ProviderError) as caught:
            await self.replay("claude", json.dumps(CLAUDE), code=3)
        self.assertNotIn(PROMPT, str(caught.exception))

    async def test_unknown_provider_and_recursion_do_not_launch(self):
        with patch("providers.asyncio.create_subprocess_exec") as spawn:
            with self.assertRaises(providers.ProviderError):
                await providers.ask("sh", PROMPT, SCHEMA)
            with (
                patch.dict(os.environ, AGENT_RELAY_CHILD="1"),
                self.assertRaises(providers.ProviderError),
            ):
                await providers.ask("codex", PROMPT, SCHEMA)
            spawn.assert_not_called()

    async def test_timeout_and_cancellation_stop_child_group(self):
        for cancel in (True, False):
            launched = asyncio.Event()

            async def sleeping_child(*args, **kwargs):
                self.directory = Path(kwargs["cwd"])
                self.child = await SPAWN(
                    sys.executable,
                    "-c",
                    "import os, time\nos.fork()\ntime.sleep(5)",
                    **kwargs,
                )
                launched.set()
                return self.child

            with (
                self.subTest(cancel=cancel),
                patch(
                    "providers.asyncio.create_subprocess_exec",
                    side_effect=sleeping_child,
                ),
                patch.object(providers, "TIMEOUT_SECONDS", 0.2),
            ):
                task = asyncio.create_task(providers.ask("codex", PROMPT, SCHEMA))
                await asyncio.wait_for(launched.wait(), 2)
                if cancel:
                    task.cancel()
                with self.assertRaises(
                    asyncio.CancelledError if cancel else providers.ProviderError
                ):
                    await asyncio.wait_for(task, 2)
                self.assertIsNotNone(self.child.returncode)
                self.assertFalse(self.directory.exists())
