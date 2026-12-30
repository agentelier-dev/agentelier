# ABOUTME: Exercises cross-provider handovers using local packets and mock desktop adapters.
# ABOUTME: Checks history links, session continuity and failure handling without opening apps.

import asyncio
import json
import sys
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import desktop
import server
from jobs import read_json, session_title, write_json
from packets import context_page


class HandoverTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.repo = self.home / "checkout with spaces"
        self.repo.mkdir()
        self.history = self.enterContext(patch("desktop.export_history"))
        self.history.return_value = [{"role": "user", "text": "Personal note"}]
        self.seed = self.enterContext(patch("desktop.run_agent"))
        self.open = self.enterContext(patch("desktop.reopen"))
        self.name = self.enterContext(
            patch("desktop.set_title", return_value={"status": "named"})
        )
        self.agy = self.enterContext(patch("desktop.open_agy"))
        self.grok = self.enterContext(
            patch("desktop.open_grok", return_value={"status": "confirmation_required"})
        )
        self.copilot = self.enterContext(
            patch(
                "desktop.open_copilot", return_value={"status": "confirmation_required"}
            )
        )
        self.is_desktop = self.enterContext(
            patch("desktop.grok_is_desktop", return_value=False)
        )

    async def transfer(self, source, target, session, show=True, highlights=None):
        self.folder = desktop.state_root() / uuid4().hex
        self.folder.mkdir(mode=0o700)
        self.report = {
            "agent": target,
            "repo": str(self.repo),
            "title": session_title("handover", target, self.repo, source, "Ferry"),
        }
        return await desktop.transfer(
            self.folder,
            self.report,
            source,
            session,
            "Current state",
            "Finish review",
            str(self.home),
            [{"status": "agreed"}],
            show,
            highlights,
        )

    async def test_copilot_handover_in_both_directions_for_every_other_provider(self):
        self.agy.return_value = {"status": "spawned", "session_id": str(uuid4())}
        self.seed.return_value = (str(uuid4()), "Acknowledged")
        self.open.return_value = {"status": "open_requested"}
        for other in ("codex", "claude", "agy", "grok"):
            with self.subTest(other=other):
                sid = str(uuid4())
                status = await self.transfer(other, "copilot", sid)
                self.assertEqual(status, "confirmation_required")
                self.copilot.assert_awaited_once_with(
                    self.folder.name, title=self.report["title"]
                )
                self.assertNotIn("session_id", self.report)
                self.copilot.reset_mock()
                self.assertEqual(
                    await self.transfer(other, "copilot", sid, show=False), "prepared"
                )
                self.copilot.assert_not_awaited()
                status = await self.transfer("copilot", other, sid)
                expected = {"agy": "spawned", "grok": "confirmation_required"}.get(
                    other, "open_requested"
                )
                self.assertEqual(status, expected)
                self.history.assert_awaited_with("copilot", sid, self.home)
                self.assertEqual(
                    read_json(self.folder / "brief.json")["original"],
                    {"resume": f"copilot --resume={sid}", "cwd": str(self.home)},
                )
                self.copilot.assert_not_awaited()

    async def test_app_links_are_explicit_and_never_treated_as_cli_session_ids(self):
        link = "ghapp://sessions/" + str(uuid4())
        await self.transfer("copilot", "codex", link, show=False)
        self.history.assert_not_awaited()
        brief = read_json(self.folder / "brief.json")
        self.assertEqual(brief["original"]["link"], link)
        self.assertNotIn("history", brief)
        self.assertEqual(brief["highlights"], [])
        for bad in (
            link + "?next=1",
            "ghapp://sessions/../other",
            "ghapp://session/new",
            "https://example.org",
        ):
            with self.assertRaises(ValueError):
                await self.transfer("copilot", "claude", bad)
        with self.assertRaises(ValueError):
            await self.transfer(
                "copilot", "codex", link, highlights=[{"role": "user", "number": 1}]
            )
        self.seed.assert_not_awaited()

    async def test_copilot_review_does_not_rerun_or_change_the_worker(self):
        sid = str(uuid4())
        folder = desktop.state_root() / uuid4().hex
        folder.mkdir(mode=0o700)
        report = dict(
            agent="copilot",
            title="Relay · Store · Claude → Copilot · Worker",
            session_id=sid,
            worktree=str(self.repo),
            checkout={},
            summary="Fixed retries.",
            tests=[{"exit_code": 0}],
            patch=str(folder / "changes.patch"),
        )
        result = await desktop.show_worker(folder, report)
        self.assertEqual(result["status"], "confirmation_required")
        self.copilot.assert_awaited_once_with(folder.name, title=report["title"])
        self.assertEqual(report["session_id"], sid)
        brief = read_json(folder / "brief.json")
        self.assertIn("Fixed retries.", brief["summary"])
        self.assertEqual(brief["original"]["resume"], f"copilot --resume={sid}")
        for call in (self.seed, self.open, self.grok, self.name, self.agy):
            call.assert_not_awaited()

    async def test_codex_claude_agy_routes_keep_the_chain_and_checkout(self):
        session = str(uuid4())
        previous = None
        # The next source is the prior recipient, spanning all ordered pairs.
        route = ("claude", "codex", "agy", "claude", "agy", "codex", "claude")
        for source, target in zip(route, route[1:]):
            with self.subTest(source=source, target=target):
                for call in (self.seed, self.open, self.agy, self.name):
                    call.reset_mock()
                dest = str(uuid4())
                self.seed.return_value = (dest, "Ready")
                self.open.return_value = {
                    "status": "open_requested",
                    "session_id": dest,
                }
                self.agy.return_value = {"status": "spawned", "session_id": dest}
                status = await self.transfer(source, target, session)
                self.history.assert_awaited_with(source, session, self.home)
                context = read_json(self.folder / "context.json")
                self.assertEqual(context["workspace"], str(self.repo))
                self.assertEqual(context["source_session"], session)
                self.assertEqual(context["related"], [{"status": "agreed"}])
                self.assertEqual(
                    context["history"], (self.folder / "history.json").as_uri()
                )
                if previous:
                    self.assertEqual(context["previous"]["run_id"], previous)
                self.assertEqual(self.report["session_id"], dest)
                if target == "agy":
                    self.assertEqual(status, "spawned")
                    self.seed.assert_not_awaited()
                    self.open.assert_not_awaited()
                    self.agy.assert_awaited_once_with(self.folder.name)
                    arg = read_json(self.folder / "desktop.json")["prompt"]
                    self.assertEqual(
                        read_json(self.folder / "desktop.json")["title"],
                        self.report["title"],
                    )
                    self.name.assert_not_awaited()
                    self.assertIn(self.folder.name, arg)
                    self.assertNotIn(context["summary"], arg)
                else:
                    self.assertEqual(status, "open_requested")
                    self.agy.assert_not_awaited()
                    self.open.assert_awaited_once_with(target, dest, self.repo)
                    self.name.assert_awaited_once_with(
                        target, dest, self.repo, self.report["title"]
                    )
                    arg = self.seed.await_args.args[2]
                    self.seed.assert_awaited_once_with(
                        target, self.repo, arg, self.folder, [], handover=True
                    )
                    self.assertIn(context["history"], arg)
                    self.assertIn(self.history.return_value[0]["text"], arg)
                brief = read_json(self.folder / "brief.json")
                self.assertTrue(arg.startswith("Relay · Ferry · "))
                self.assertEqual(brief["highlights"][0]["text"], "Personal note")
                self.assertNotIn("related", brief)
                previous, session = self.folder.name, dest

    async def test_each_source_can_request_a_grok_chat_without_seeding_the_cli(self):
        for source in ("claude", "codex", "agy"):
            with self.subTest(source=source):
                session = str(uuid4())
                status = await self.transfer(source, "grok", session)
                self.assertEqual(status, "confirmation_required")
                self.assertNotIn("session_id", self.report)
                self.assertIn("→ Grok Build · Handover", self.report["title"])
                self.grok.assert_awaited_once_with(
                    self.folder.name, title=self.report["title"]
                )
                brief = json.loads(self.pages("brief"))
                self.assertEqual(brief["source_session"], session)
                self.assertEqual(brief["workspace"], str(self.repo))
                self.assertEqual(brief["highlights"][0]["text"], "Personal note")
                self.grok.reset_mock()
        status = await self.transfer("codex", "grok", str(uuid4()), show=False)
        self.assertEqual(status, "prepared")
        for call in (self.grok, self.agy, self.seed, self.open, self.name):
            call.assert_not_awaited()

    async def test_grok_tui_sources_link_the_original_checkout_for_each_recipient(self):
        for target in ("codex", "claude", "agy"):
            with self.subTest(target=target):
                source, dest = str(uuid4()), str(uuid4())
                self.seed.return_value = (dest, "Ready")
                self.open.return_value = {
                    "status": "open_requested",
                    "session_id": dest,
                }
                self.agy.return_value = {"status": "spawned", "session_id": dest}
                await self.transfer("grok", target, source)
                self.history.assert_awaited_with("grok", source, self.home)
                self.assertEqual(self.report["session_id"], dest)
                self.assertEqual(
                    json.loads(self.pages("brief"))["original"],
                    {"resume": f"grok --resume {source}", "cwd": str(self.home)},
                )
                self.grok.assert_not_awaited()

    async def test_grok_desktop_source_never_advertises_tui_resume(self):
        session = str(uuid4())
        self.is_desktop.return_value = True
        await self.transfer("grok", "codex", session, show=False)
        self.is_desktop.assert_called_once_with(session, self.home)
        self.assertEqual(
            json.loads(self.pages("brief"))["original"],
            {"desktop_conversation": session, "cwd": str(self.home)},
        )

    async def test_only_a_draft_can_skip_the_desktop(self):
        args = dict(
            source="claude",
            agent="agy",
            repo=str(self.repo),
            source_session=str(uuid4()),
            summary="Review",
            next_steps="Wait",
            label="Ferry",
        )
        with patch("server.launch") as launch:
            with self.assertRaises(ValueError):
                await server.handover(**args, desktop=False)
            launch.assert_not_called()
            await server.handover(**args)
            self.assertIs(launch.call_args.kwargs["desktop"], True)
            await server.prepare_handover(**args)
            self.assertIs(launch.call_args.kwargs["desktop"], False)

    async def test_worker_visibility_is_separate_from_goal_retries(self):
        args = dict(
            agent="agy",
            host="codex",
            repo=str(self.repo),
            task="Implement ferry",
            tests=[["check"]],
            label="Ferry",
        )
        with patch("server.launch") as launch:
            with self.assertRaises(ValueError):
                await server.worktree(**args, max_attempts=2)
            launch.assert_not_called()
            await server.worktree(**args, goal="Pass checks", max_attempts=2)
            self.assertIs(launch.call_args.kwargs["desktop"], False)
            self.assertEqual(launch.call_args.kwargs["max_attempts"], 2)
            await server.worktree(**args, desktop=True)
            self.assertIs(launch.call_args.kwargs["desktop"], True)
        self.assertEqual(
            session_title("worktree", "agy", self.repo, "codex", "Ferry"),
            "Relay · Ferry · Codex → AGY · Worker",
        )
        with self.assertRaises(ValueError):
            session_title("worktree", "agy", self.repo, label="Two\nlines")

    async def test_export_without_launch_keeps_every_message_and_supports_paging(self):
        self.history.return_value.append({"role": "assistant", "text": "λ" * 24000})
        status = await self.transfer("agy", "claude", str(uuid4()), False)
        self.assertEqual(status, "prepared")
        whole = self.pages("history")
        self.assertEqual(json.loads(whole), self.history.return_value)
        self.assertEqual(
            json.loads(self.pages("message-2")), self.history.return_value[-1]
        )
        self.seed.assert_not_awaited()
        self.open.assert_not_awaited()
        self.agy.assert_not_awaited()

    def pages(self, section):
        cursor = 0
        chunks = []
        while cursor is not None:
            page = context_page(self.folder.name, section, cursor)
            chunks.append(page["content"])
            if page["next_offset"] is not None:
                self.assertGreater(page["next_offset"], cursor)
            cursor = page["next_offset"]
        return "".join(chunks)

    def test_raw_byte_paging_keeps_crlf_and_utf8_boundaries(self):
        self.folder = desktop.state_root() / uuid4().hex
        self.folder.mkdir(mode=0o700)
        for part in (b"\r", b"\r\n", b"\xc2\xff", "🧭".encode()):
            data = b"a" * 15999 + part + b"b" * 101 + b"\xe2"
            (self.folder / "test-1.log").write_bytes(data)
            self.assertEqual(self.pages("test-1"), data.decode(errors="replace"))

    async def test_only_selected_excerpts_reach_the_receiver(self):
        session = str(uuid4())
        self.seed.return_value = session, "Ready"
        self.open.return_value = {"session_id": session, "status": "open_requested"}
        self.history.return_value = [
            dict(role="user", text="Goal for the project"),
            dict(role="assistant", text="Verified " + ("z" * 100000)),
            dict(role="user", text="Unrelated note"),
            dict(role="assistant", phase="commentary", text="Progress update"),
        ]
        await self.transfer(
            "agy",
            "claude",
            str(uuid4()),
            highlights=[
                dict(role="user", number=1, offset=5),
                dict(role="assistant", number=-1),
            ],
        )
        prompt = self.seed.await_args.args[2]
        brief = json.loads(self.pages("brief"))
        self.assertIn("for the project", prompt)
        self.assertIn("Verified", prompt)
        self.assertNotIn("Unrelated note", prompt)
        self.assertNotIn("Progress update", prompt)
        self.assertLess(len(prompt), 3000)
        self.assertTrue(brief["highlights"][1]["partial"])
        self.assertEqual(len(brief["highlights"][1]["text"]), 400)
        self.assertEqual(
            json.loads(self.pages(brief["highlights"][1]["section"])),
            self.history.return_value[1],
        )
        await self.transfer("agy", "claude", str(uuid4()), highlights=[])
        self.assertEqual(json.loads(self.pages("brief"))["highlights"], [])
        with self.assertRaises(ValueError):
            await self.transfer(
                "agy", "claude", str(uuid4()), highlights=[dict(role="user", number=3)]
            )

    def test_interrupted_job_reports_agree(self):
        self.folder = desktop.state_root() / uuid4().hex
        self.folder.mkdir(mode=0o700)
        (self.folder / "active").touch()
        write_json(self.folder / "report.json", dict(status="running"))
        self.assertEqual(json.loads(self.pages("report"))["status"], "failed")
        self.assertEqual(read_json(self.folder / "report.json")["status"], "failed")

    def test_review_exposes_only_patch_and_numbered_logs(self):
        folder = desktop.state_root() / uuid4().hex
        folder.mkdir(mode=0o700)
        (folder / "changes.patch").write_text("diff")
        (folder / "test-1.log").write_bytes(b"test output\xff")
        (folder / "request.json").write_text("private")
        (folder / "test-2.log").symlink_to(folder / "request.json")
        self.assertEqual(context_page(folder.name, "patch", 0)["content"], "diff")
        self.assertEqual(
            context_page(folder.name, "test-1", 0)["content"],
            "test output\ufffd",
        )
        for section in ("request", "../request", "test-2", "test-13", "worker"):
            with self.assertRaises(ValueError):
                context_page(folder.name, section, 0)

    async def test_export_failure_prevents_opening_an_empty_session(self):
        self.history.side_effect = ValueError("Missing session")
        with self.assertRaises(ValueError):
            await self.transfer("codex", "claude", str(uuid4()))
        self.seed.assert_not_awaited()
        self.open.assert_not_awaited()

    async def test_uncertain_agy_receipt_does_not_invent_destination(self):
        self.agy.return_value = {"status": "uncertain"}
        status = await self.transfer("claude", "agy", str(uuid4()))
        self.assertEqual(status, "uncertain")
        self.assertNotIn("session_id", self.report)
        self.agy.assert_awaited_once()
        self.seed.assert_not_awaited()

    async def test_worker_reopens_original_native_session_without_reseeding(self):
        for agent in ("codex", "claude"):
            session = str(uuid4())
            report = {"agent": agent, "session_id": session, "worktree": str(self.repo)}
            await desktop.show_worker(self.home, report)
            self.open.assert_awaited_with(agent, session, self.repo)
        self.seed.assert_not_awaited()
        self.history.assert_not_awaited()

    async def test_agy_review_keeps_the_worker_id_separate_from_the_desktop_id(self):
        session, destination = str(uuid4()), str(uuid4())
        (self.home / ".gemini" / "antigravity-cli" / "brain" / session).mkdir(
            parents=True
        )
        folder = desktop.state_root() / uuid4().hex
        folder.mkdir(mode=0o700)
        report = dict(
            agent="agy",
            session_id=session,
            worktree=str(self.repo),
            checkout={"path": str(self.repo)},
            summary="Edited files",
            tests=[{"exit_code": 1}],
            patch=str(folder / "changes.patch"),
        )
        self.agy.return_value = {"status": "spawned", "session_id": destination}
        result = await desktop.show_worker(folder, report)
        self.history.assert_awaited_once_with("agy", session, self.repo)
        self.assertEqual(result["session_id"], destination)
        context = read_json(folder / "context.json")
        self.assertEqual(context["worker_session"], session)
        self.assertEqual(context["original"]["resume"], f"agy --conversation {session}")
        self.assertEqual(context["tests"], report["tests"])
        self.assertEqual(context["checkout"], report["checkout"])
        self.assertEqual(
            read_json(desktop.index_path("agy", destination))["run_id"], folder.name
        )
        desktop.index_path("agy", destination).unlink()
        (folder / "agy-receipt.json").touch()
        await desktop.show_worker(folder, report)
        self.assertEqual(
            read_json(desktop.index_path("agy", destination))["run_id"], folder.name
        )
        self.history.assert_awaited_once()
        self.seed.assert_not_awaited()

    async def test_grok_review_links_the_worker_without_rerunning_or_renaming_it(self):
        session = str(uuid4())
        folder = desktop.state_root() / uuid4().hex
        folder.mkdir(mode=0o700)
        self.history.return_value.append(
            dict(role="assistant", text='{"report":"Edited files"}')
        )
        report = dict(
            agent="grok",
            title="Relay · Ferry · AGY → Grok Build · Worker",
            session_id=session,
            worktree=str(self.repo),
            checkout={"path": str(self.repo)},
            summary="Edited files",
            tests=[{"exit_code": 1}],
            patch=str(folder / "changes.patch"),
        )
        result = await desktop.show_worker(folder, report)
        self.history.assert_awaited_once_with("grok", session, self.repo)
        self.grok.assert_awaited_once_with(folder.name, title=report["title"])
        self.assertEqual(result["status"], "confirmation_required")
        self.assertNotIn("session_id", result)
        self.assertEqual(report["session_id"], session)
        brief = read_json(folder / "brief.json")
        self.assertEqual(brief["original"]["resume"], f"grok --resume {session}")
        self.assertEqual(brief["workspace"], str(self.repo))
        self.assertEqual(brief["highlights"], [])
        self.assertEqual(
            brief["summary"], "Worker finished. Test exit codes: [1]\nEdited files"
        )
        self.assertEqual(read_json(folder / "history.json"), self.history.return_value)
        self.assertEqual(read_json(folder / "context.json")["tests"], report["tests"])
        for call in (self.seed, self.name, self.open, self.agy):
            call.assert_not_awaited()


class LaunchTests(unittest.IsolatedAsyncioTestCase):
    @unittest.skipIf(os.name == "nt", "Unix pseudo-terminal")
    async def test_claude_desktop_receives_a_terminal(self):
        async def launch(*args, **kwargs):
            self.assertTrue(os.isatty(kwargs["stdin"]))
            self.assertTrue(os.isatty(kwargs["stdout"]))
            self.assertEqual(args[1:3], ("--desktop", "--resume"))
            return await original(
                sys.executable,
                "-c",
                "import sys; sys.stdout.write('x'*65536); sys.stderr.write('y'*65536)",
                **kwargs,
            )

        original = desktop.asyncio.create_subprocess_exec
        with patch("asyncio.create_subprocess_exec", side_effect=launch):
            result = await asyncio.wait_for(
                desktop.reopen("claude", str(uuid4()), Path.cwd()), 2
            )
            self.assertEqual(result["status"], "open_requested")

    @unittest.skipIf(os.name == "nt", "Unix URI launcher")
    async def test_desktop_request_is_distinct_from_verified_delivery(self):
        session = str(uuid4())
        repo = Path("/workspace")
        with (
            patch("asyncio.create_subprocess_exec") as spawn,
            patch("desktop.show_codex", return_value={"status": "grouped"}) as sidebar,
        ):
            for code, expected in ((0, "open_requested"), (1, "unavailable")):
                spawn.return_value.returncode = code
                result = await desktop.reopen("codex", session, repo)
                sidebar.assert_awaited_with(session, repo)
                self.assertEqual(result["sidebar"]["status"], "grouped")
                self.assertEqual(result["status"], expected)
                self.assertEqual(result["session_id"], session)
                self.assertIn(f"codex://threads/{session}", spawn.await_args.args)
                self.assertEqual(spawn.await_args.kwargs["cwd"], repo)
