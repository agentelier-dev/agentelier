# ABOUTME: Exercises title assignment without renaming any real provider sessions.
# ABOUTME: Checks verification, preservation of existing titles and exact worktree scoping.

import asyncio
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call, patch
from uuid import uuid4

from session_titles import set_title, show_codex


class SessionTitleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.repo = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.session = str(uuid4())
        self.title = "Ferry • Relay"
        self.section = {"id": str(uuid4()), "name": "Relay"}
        self.enterContext(patch("session_titles.state_root", return_value=self.repo))
        self.request = AsyncMock()
        server = self.enterContext(patch("session_titles.codex_server"))
        server.return_value.__aenter__.return_value = self.request
        self.sdk = SimpleNamespace(get_session_info=Mock(), rename_session=Mock())
        self.enterContext(patch.dict(sys.modules, claude_agent_sdk=self.sdk))

    def thread(self, name=None, section=None):
        return {
            "thread": {
                "id": self.session,
                "cwd": str(self.repo),
                "name": name,
                "section": section,
            }
        }

    def info(self, title=None):
        return SimpleNamespace(
            session_id=self.session, cwd=str(self.repo), custom_title=title
        )

    async def test_codex_names_persisted_thread_without_resuming_it(self):
        self.request.side_effect = [self.thread(), {}, self.thread(self.title)]
        result = await set_title("codex", self.session, self.repo, self.title)
        self.assertEqual(result, {"status": "named", "title": self.title})
        read = call("thread/read", threadId=self.session)
        rename = call("thread/name/set", threadId=self.session, name=self.title)
        self.assertEqual(self.request.await_args_list, [read, rename, read])

    async def test_claude_names_only_the_requested_project_session(self):
        self.sdk.get_session_info.side_effect = [self.info(), self.info(self.title)]
        result = await set_title("claude", self.session, self.repo, self.title)
        self.assertEqual(result, {"status": "named", "title": self.title})
        self.sdk.rename_session.assert_called_once_with(
            self.session, self.title, directory=str(self.repo)
        )
        self.assertEqual(
            self.sdk.get_session_info.call_args_list,
            [call(self.session, directory=str(self.repo))] * 2,
        )

    async def test_existing_titles_take_priority(self):
        self.request.return_value = self.thread("My title")
        self.sdk.get_session_info.return_value = self.info("My title")
        for agent in ("codex", "claude"):
            result = await set_title(agent, self.session, self.repo, self.title)
            self.assertEqual(result, {"status": "unchanged", "title": "My title"})
        self.request.assert_awaited_once_with("thread/read", threadId=self.session)
        self.sdk.rename_session.assert_not_called()

    async def test_mismatched_workspace_or_id_cannot_be_renamed(self):
        self.request.return_value = self.thread()
        self.sdk.get_session_info.return_value = self.info()
        for agent in ("codex", "claude"):
            for session, cwd in (
                (str(uuid4()), self.repo),
                (self.session, self.repo.parent),
            ):
                self.assertEqual(
                    await set_title(agent, session, cwd, self.title),
                    {"status": "unavailable"},
                )
        self.assertEqual(self.request.await_count, 2)
        self.sdk.rename_session.assert_not_called()

    async def test_no_success_without_provider_confirmation(self):
        self.request.side_effect = [self.thread(), {}, self.thread()]
        self.sdk.get_session_info.side_effect = [self.info(), None]
        for agent in ("codex", "claude"):
            self.assertEqual(
                await set_title(agent, self.session, self.repo, self.title),
                {"status": "unavailable"},
            )

    async def test_unavailable_providers_are_nonfatal(self):
        self.request.side_effect = TimeoutError
        self.sdk.get_session_info.side_effect = FileNotFoundError
        for agent in ("codex", "claude", "agy"):
            self.assertEqual(
                await set_title(agent, self.session, self.repo, self.title),
                {"status": "unavailable"},
            )

    async def test_visible_work_appends_to_existing_section_after_paging(self):
        self.request.side_effect = [
            self.thread(),
            {"data": [{"name": "Relay · Moon Ferry"}], "nextCursor": "next"},
            {"data": [self.section], "nextCursor": None},
            self.thread(),
            {},
            self.thread(section=self.section),
        ]
        result = await show_codex(self.session, self.repo)
        self.assertEqual(
            result,
            dict(status="grouped", section="Relay", section_id=self.section["id"]),
        )
        self.assertEqual(
            self.request.await_args_list[4],
            call(
                "thread/section/move",
                threadId=self.session,
                sectionId=self.section["id"],
            ),
        )

    async def test_never_reorders_a_grouped_thread(self):
        pinned = {"id": str(uuid4()), "name": "Pinned"}
        self.request.return_value = self.thread(section=pinned)
        result = await show_codex(self.session, self.repo)
        self.assertEqual(
            result, dict(status="unchanged", section="Pinned", section_id=pinned["id"])
        )
        self.request.assert_awaited_once_with("thread/read", threadId=self.session)

    async def test_respects_move_while_listing_sections(self):
        self.request.side_effect = [
            self.thread(),
            {"data": [self.section], "nextCursor": None},
            self.thread(section={"id": "project", "name": "Project"}),
        ]
        result = await show_codex(self.session, self.repo)
        self.assertEqual(result["status"], "unchanged")
        self.assertEqual(self.request.await_count, 3)

    async def test_concurrent_workers_create_one_section(self):
        sections = []
        placements = {}

        async def rpc(method, **params):
            if method == "thread/read":
                tid = params["threadId"]
                return {
                    "thread": dict(
                        id=tid, cwd=str(self.repo), section=placements.get(tid)
                    )
                }
            if method == "threadSection/list":
                return {"data": sections.copy(), "nextCursor": None}
            if method == "threadSection/create":
                await asyncio.sleep(0)
                sections.append(self.section)
                return {"section": self.section}
            self.assertEqual(method, "thread/section/move")
            placements[params["threadId"]] = self.section
            return {}

        self.request.side_effect = rpc
        results = await asyncio.gather(
            show_codex(self.session, self.repo), show_codex(str(uuid4()), self.repo)
        )
        self.assertEqual([r["status"] for r in results], ["grouped", "grouped"])
        self.assertEqual(sections, [self.section])

    async def test_wrong_checkout_or_missing_section_api_is_nonfatal(self):
        self.request.return_value = self.thread()
        self.assertEqual(
            await show_codex(self.session, self.repo.parent), {"status": "unavailable"}
        )
        self.request.assert_awaited_once_with("thread/read", threadId=self.session)
        self.request.side_effect = [self.thread(), ValueError("unsupported")]
        self.assertEqual(
            await show_codex(self.session, self.repo), {"status": "unavailable"}
        )
