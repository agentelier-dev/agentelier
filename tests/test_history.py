# ABOUTME: Exercises local session export using synthetic provider history.
# ABOUTME: Checks pagination, directory scoping and exclusion of non-message data.

import asyncio
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from history import export_history


class HistoryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.repo = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.session = str(uuid4())
        self.enterContext(patch("history.Path.home", return_value=self.repo))

    async def test_invalid_identifiers_cannot_select_another_file(self):
        for invalid in ("", "../" + self.session, self.session + "/other"):
            with self.assertRaisesRegex(ValueError, "UUID"):
                await export_history("agy", invalid, self.repo)
        with self.assertRaisesRegex(ValueError, "No visible"):
            await export_history("agy", self.session, self.repo)

    def agy_log(self, *rows, client="antigravity-cli", filename="transcript.jsonl"):
        path = (
            self.repo
            / ".gemini"
            / client
            / "brain"
            / self.session
            / ".system_generated/logs"
            / filename
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n\n".join(map(json.dumps, rows)), encoding="utf-8")
        return path

    async def test_agy_reads_only_explicit_text_and_planner_output(self):
        rows = [
            {
                "type": "USER_INPUT",
                "source": "USER_EXPLICIT",
                "content": "<USER_REQUEST>\n1 < 2\n</USER_REQUEST>\n<ADDITIONAL_METADATA>private",
            },
            {"type": "USER_INPUT", "source": "SYSTEM", "content": "private"},
            {"type": "GENERIC", "source": "MODEL", "content": "private"},
            {"type": "PLANNER_RESPONSE", "source": "MODEL", "thinking": "private"},
            {
                "type": "PLANNER_RESPONSE",
                "source": "MODEL",
                "tool_calls": ["private"],
                "content": "Yes.",
            },
        ]
        for client in ("antigravity", "antigravity-cli"):
            log = self.agy_log(*rows, client=client)
            messages = await export_history("agy", self.session, self.repo)
            self.assertEqual(
                messages,
                [
                    {"role": "user", "text": "1 < 2"},
                    {"role": "assistant", "text": "Yes."},
                ],
            )
            log.unlink()

    async def test_agy_prefers_full_transcript_for_long_user_and_assistant_messages(
        self,
    ):
        question = "question start " + "ø" * 150_000 + " question end"
        answer = "answer start " + "ŋ" * 12_000 + " answer end"
        user = {"type": "USER_INPUT", "source": "USER_EXPLICIT"}
        assistant = {"type": "PLANNER_RESPONSE", "source": "MODEL"}
        self.agy_log(
            dict(user, content=question[:4000], truncated_fields=["content"]),
            dict(assistant, content=answer[:4000], truncated_fields=["content"]),
        )
        self.agy_log(
            dict(
                user,
                content=f"<USER_REQUEST>\n{question}\n</USER_REQUEST>\n<ADDITIONAL_METADATA>private",
            ),
            dict(
                assistant,
                content=answer,
                thinking="private",
                truncated_fields=["thinking"],
            ),
            filename="transcript_full.jsonl",
        )
        history = await export_history("agy", self.session, self.repo)
        self.assertEqual(
            history,
            [{"role": "user", "text": question}, {"role": "assistant", "text": answer}],
        )

    async def test_agy_rejects_truncated_visible_fields_even_if_some_messages_are_complete(
        self,
    ):
        for filename in ("transcript.jsonl", "transcript_full.jsonl"):
            self.agy_log(
                {
                    "type": "USER_INPUT",
                    "source": "USER_EXPLICIT",
                    "content": "Question",
                },
                {
                    "type": "PLANNER_RESPONSE",
                    "source": "MODEL",
                    "content": "Short",
                    "truncated_fields": ["content"],
                },
                filename=filename,
            )
            with self.assertRaisesRegex(ValueError, "truncated"):
                await export_history("agy", self.session, self.repo)

    async def test_claude_reads_named_session_in_repo(self):
        read = Mock(
            return_value=[
                SimpleNamespace(type="user", message={"content": "Ask"}),
                SimpleNamespace(
                    type="assistant",
                    message={
                        "content": [
                            {"type": "thinking", "text": "private"},
                            {"type": "text", "text": "Result"},
                            {"type": "tool_use", "text": "private"},
                        ]
                    },
                ),
                SimpleNamespace(
                    type="user",
                    message={"content": [{"type": "tool_result", "text": "private"}]},
                ),
            ]
        )
        sdk = SimpleNamespace(get_session_messages=read)
        with patch.dict(sys.modules, claude_agent_sdk=sdk):
            messages = await export_history("claude", self.session, self.repo)
        read.assert_called_once_with(self.session, directory=str(self.repo))
        self.assertEqual(
            messages,
            [
                {"role": "user", "text": "Ask"},
                {"role": "assistant", "text": "Result"},
            ],
        )

    def codex(self, cwd, *responses):
        self.enterContext(
            patch("codex_server.command", side_effect=lambda *args: list(args))
        )
        proc = Mock()
        proc.wait = AsyncMock()
        proc.stdin.drain = AsyncMock()
        proc.stdout = asyncio.StreamReader()
        proc.stdout.feed_data(b'{"method":"notification"}\n')
        thread = {"thread": {"id": self.session, "cwd": str(cwd)}}
        for index, result in enumerate(({}, thread, *responses), start=1):
            proc.stdout.feed_data(
                json.dumps({"id": index, "result": result}).encode() + b"\n"
            )
        proc.stdout.feed_eof()
        self.enterContext(
            patch("history.asyncio.create_subprocess_exec", return_value=proc)
        )
        return proc

    async def test_codex_reads_every_page_in_order(self):
        proc = self.codex(
            self.repo,
            {
                "data": [
                    {
                        "items": [
                            {
                                "type": "userMessage",
                                "content": [{"type": "text", "text": "Ask"}],
                            },
                            {"type": "reasoning", "text": "private"},
                            {"type": "commandExecution", "text": "private"},
                        ]
                    }
                ],
                "nextCursor": "page2",
            },
            {
                "data": [{"items": [{"type": "agentMessage", "text": "Answer"}]}],
                "nextCursor": None,
            },
        )
        messages = await export_history("codex", self.session, self.repo)
        self.assertEqual(
            messages,
            [
                {"role": "user", "text": "Ask"},
                {"role": "assistant", "text": "Answer"},
            ],
        )
        requests = [json.loads(c.args[0]) for c in proc.stdin.write.call_args_list]
        self.assertEqual(
            [r["method"] for r in requests],
            [
                "initialize",
                "initialized",
                "thread/read",
                "thread/turns/list",
                "thread/turns/list",
            ],
        )
        params = requests[-1]["params"]
        self.assertEqual(params["cursor"], "page2")
        self.assertEqual(params["itemsView"], "full")
        self.assertEqual(params["sortDirection"], "asc")
        proc.stdin.close.assert_called_once()

    async def test_codex_rejects_another_workspace_before_reading_turns(self):
        proc = self.codex(self.repo.parent)
        with self.assertRaisesRegex(ValueError, "workspace"):
            await export_history("codex", self.session, self.repo)
        self.assertEqual(proc.stdin.write.call_count, 3)
        proc.stdin.close.assert_called_once()

    async def test_codex_marks_public_commentary_and_skips_hidden_messages(self):
        def answer(phase, text, **kwargs):
            return dict(type="agentMessage", phase=phase, text=text, **kwargs)

        items = [
            answer("commentary", "Working"),
            answer("analysis", "private"),
            answer("final_answer", "private", moderation={"display": {"mode": "hide"}}),
            answer(
                "final_answer", "private", moderation={"display": {"mode": "block"}}
            ),
            answer("partial_answer", "Part one"),
            answer("final_answer", "Part two"),
        ]
        self.codex(self.repo, {"data": [{"items": items}], "nextCursor": None})
        self.assertEqual(
            await export_history("codex", self.session, self.repo),
            [
                {"role": "assistant", "text": "Working", "phase": "commentary"},
                {"role": "assistant", "text": "Part one"},
                {"role": "assistant", "text": "Part two"},
            ],
        )
