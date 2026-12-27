# ABOUTME: Exercises durable jobs against a real Git worktree with a dirty parent checkout.
# ABOUTME: Checks patch completeness, independent test results and partial work on cancellation.

import asyncio
import fcntl
import io
import json
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import jobs
import workspace


class WorkspaceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.repo = root / "parent repo"
        self.repo.mkdir()
        workspace.git(self.repo, "init", "-b", "main")
        (self.repo / "tracked").write_text("base")
        workspace.git(self.repo, "add", "tracked")
        workspace.git(
            self.repo,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.test",
            "commit",
            "-m",
            "base",
        )
        (self.repo / "tracked").write_text("staged parent")
        workspace.git(self.repo, "add", "tracked")
        (self.repo / "tracked").write_text("dirty parent")
        (self.repo / "private").write_text("only in parent")
        self.folder = root / uuid4().hex
        self.folder.mkdir(mode=0o700)
        self.enterContext(patch("jobs.packet_dir", return_value=self.folder))
        self.enterContext(patch("desktop.state_root", return_value=root))
        self.worker = self.enterContext(patch("workspace.run_agent"))
        self.lock = self.enterContext((self.folder / "active").open("xb"))
        fcntl.flock(self.lock, fcntl.LOCK_EX)
        jobs.progress(
            self.folder,
            {},
            id=self.folder.name,
            kind="worktree",
            agent="claude",
            repo=str(self.repo),
            status="running",
        )

    def start(self, *tests, desktop=False, **options):
        jobs.write_json(
            self.folder / "request.json",
            dict(task="Edit the file", tests=tests, desktop=desktop, **options),
        )
        return asyncio.create_task(jobs.run(self.folder))

    def test_goal_requires_a_limit_and_nonblank_objective_for_retries(self):
        for goal, attempts in [
            ("", 2),
            (" ", 1),
            ("x" * 1201, 2),
            ("fix", True),
            ("fix", 1.5),
            ("fix", 0),
            ("fix", 4),
        ]:
            with (
                self.subTest(goal=goal, attempts=attempts),
                self.assertRaises(ValueError),
            ):
                workspace.validate_goal(goal, attempts)

    async def test_goal_retry_keeps_checkout_and_all_evidence_until_success(self):
        title = "Moon Ferry boarding"
        sessions = [str(uuid4()), str(uuid4())]
        jobs.progress(self.folder, jobs.read_job(self.folder.name), title=title)

        async def edit(agent, tree, prompt, folder, tests):
            self.assertEqual(prompt.splitlines()[0], title)
            data = json.loads(prompt.splitlines()[-1])
            self.assertEqual(data["goal"], "Keep the ferry full")
            self.assertEqual(data["max_attempts"], 3)
            attempt = data["attempt"]
            if attempt == 1:
                self.assertNotIn("failed_tests", data)
            else:
                self.assertEqual((tree / "tracked").read_text(), "first")
                self.assertEqual(data["failed_tests"], [{"test": 2, "exit_code": 7}])
                running = jobs.read_job(self.folder.name)
                self.assertEqual(running["tests"], [])
                for field in (
                    "summary",
                    "patch",
                    "session_id",
                    "naming",
                    "verification_changed",
                ):
                    self.assertNotIn(field, running)
            for name in ("worker.jsonl", "worker.stderr.log"):
                with (folder / name).open("x") as stream:
                    stream.write(str(attempt))
            (tree / "tracked").write_text("first" if attempt == 1 else "final")
            return sessions[attempt - 1], f"attempt {attempt}"

        self.worker.side_effect = edit
        check = """from pathlib import Path
value = Path('tracked').read_text()
print(value)
raise SystemExit(0 if value == 'final' else 7)"""
        with (
            patch("workspace.set_title", return_value={"status": "named"}) as name,
            patch(
                "desktop.show_worker", return_value={"status": "open_requested"}
            ) as show,
        ):
            await self.start(
                [sys.executable, "-c", "pass"],
                [sys.executable, "-c", check],
                desktop=True,
                goal="Keep the ferry full",
                max_attempts=3,
            )
        report = jobs.read_job(self.folder.name)
        self.assertEqual(report["status"], "review", report)
        self.assertEqual(self.worker.await_count, 2)
        self.assertEqual(name.await_count, 2)
        name.assert_awaited_with("claude", sessions[1], Path(report["worktree"]), title)
        self.assertEqual(report["naming"]["status"], "named")
        self.assertEqual(report["session_id"], sessions[1])
        show.assert_awaited_once()
        self.assertEqual(report["desktop"]["status"], "open_requested")
        first, final = report["attempts"]
        self.assertEqual([first["session_id"], final["session_id"]], sessions)
        self.assertEqual(first["exit_codes"], [0, 7])
        self.assertEqual(final["exit_codes"], [0, 0])
        for entry, directory, content in (
            (first, self.folder / "attempt-1", "first"),
            (final, self.folder, "final"),
        ):
            snapshot = jobs.read_json(Path(entry["report"]))
            self.assertEqual(snapshot["status"], entry["status"])
            self.assertEqual(snapshot["session_id"], entry["session_id"])
            link = jobs.read_json(
                self.folder.parent / f"claude-{entry['session_id']}.json"
            )
            self.assertEqual(link["run_id"], self.folder.name)
            self.assertEqual(link["report"], (directory / "report.json").as_uri())
            self.assertEqual(
                Path(snapshot["tests"][1]["log"]).read_text(), content + "\n"
            )
            self.assertIn("+" + content, Path(snapshot["patch"]).read_text())
            self.assertEqual(
                Path(snapshot["patches"]["unstaged"]).read_bytes(),
                Path(snapshot["patch"]).read_bytes(),
            )
            for filename in ("worker.jsonl", "worker.stderr.log"):
                self.assertEqual(
                    (directory / filename).read_text(), str(entry["attempt"])
                )

    async def test_goal_stops_at_attempt_limit_and_keeps_final_failure(self):
        self.worker.side_effect = [(str(uuid4()), "Done") for _ in range(3)]
        await self.start(
            [sys.executable, "-c", "raise SystemExit(2)"],
            goal="Pass checks",
            max_attempts=3,
        )
        report = jobs.read_job(self.folder.name)
        self.assertEqual(report["status"], "tests_failed", report)
        self.assertEqual(report["attempt"], 3)
        self.assertEqual(self.worker.await_count, 3)
        self.assertEqual(len(report["attempts"]), 3)
        self.assertEqual(Path(report["tests"][0]["log"]), self.folder / "test-1.log")

    async def test_goal_stops_when_verification_modified_checkout(self):
        self.worker.return_value = str(uuid4()), "Done"
        await self.start(
            [
                sys.executable,
                "-c",
                "open('generated', 'w').close(); raise SystemExit(1)",
            ],
            goal="Pass checks",
            max_attempts=3,
        )
        report = jobs.read_job(self.folder.name)
        self.assertEqual(report["status"], "tests_failed", report)
        self.assertEqual(report["verification_changed"], ["generated"])
        self.worker.assert_awaited_once()

    async def test_goal_stops_when_verification_moves_head_on_same_branch(self):
        self.worker.return_value = str(uuid4()), "No edits"
        script = """import subprocess
from pathlib import Path
Path('generated').touch()
subprocess.run(['git', 'add', 'generated'], check=True)
subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.test',
                'commit', '-m', 'test artifact'], check=True)
raise SystemExit(1)"""
        with redirect_stderr(io.StringIO()):
            await self.start(
                [sys.executable, "-c", script], goal="Pass checks", max_attempts=2
            )
        report = jobs.read_job(self.folder.name)
        self.worker.assert_awaited_once()
        self.assertEqual(report["status"], "failed", report)
        self.assertIn("HEAD", report["error"])
        self.assertEqual(report["verification_changed"], [])
        self.assertNotEqual(
            workspace.revision(Path(report["worktree"])), report["base"]
        )
        self.assertEqual(Path(report["patch"]).read_bytes(), b"")

    async def test_goal_stops_when_test_timed_out(self):
        self.worker.return_value = str(uuid4()), "Done"
        with patch(
            "workspace.verify",
            return_value=dict(exit_code=124, timed_out=True, error=None),
        ):
            await self.start(["check"], goal="Pass checks", max_attempts=2)
        report = jobs.read_job(self.folder.name)
        self.assertEqual(report["status"], "tests_failed", report)
        self.worker.assert_awaited_once()

    async def test_pending_cancel_prevents_retry_after_failed_check(self):
        self.worker.return_value = str(uuid4()), "Done"

        async def cancel(tree, argv, log):
            (self.folder / "cancel").touch()
            return dict(exit_code=1, timed_out=False, error=None)

        with patch("workspace.verify", side_effect=cancel):
            await self.start(["check"], goal="Pass checks", max_attempts=2)
        report = jobs.read_job(self.folder.name)
        self.assertEqual(report["status"], "cancelled", report)
        self.worker.assert_awaited_once()

    async def test_cancel_during_retry_keeps_first_report_and_partial_edits(self):
        started = asyncio.Event()

        async def edit(agent, tree, *args):
            if self.worker.await_count == 1:
                return str(uuid4()), "Not done yet"
            (tree / "tracked").write_text("partial")
            started.set()
            await asyncio.Event().wait()

        self.worker.side_effect = edit
        job = self.start(
            [sys.executable, "-c", "raise SystemExit(1)"],
            goal="Pass checks",
            max_attempts=3,
        )
        await asyncio.wait_for(started.wait(), 4)
        report = await jobs.wait_job(self.folder.name, 3, cancel=True)
        await job
        self.assertEqual(report["status"], "cancelled", report)
        self.assertEqual(report["attempt"], 2)
        self.assertNotIn("session_id", report)
        self.assertEqual(len(report["attempts"]), 1)
        previous = jobs.read_json(Path(report["attempts"][0]["report"]))
        self.assertEqual(previous["status"], "tests_failed")
        self.assertIn("+partial", Path(report["patch"]).read_text())

    async def test_agy_prompt_has_title_without_attempting_rename(self):
        self.worker.return_value = str(uuid4()), "No edits"
        jobs.progress(
            self.folder, jobs.read_job(self.folder.name), agent="agy", title="Boarding"
        )
        with patch("workspace.set_title") as name:
            await self.start([sys.executable, "-c", "pass"])
        self.assertEqual(self.worker.await_args.args[2].splitlines()[0], "Boarding")
        name.assert_not_awaited()

    async def test_dirty_parent_isolated_and_review_patch_reconstructs_changes(self):
        for key in ("diff.noprefix", "diff.mnemonicPrefix", "color.diff"):
            workspace.git(
                self.repo, "config", key, "always" if key == "color.diff" else "true"
            )
        real_trees = self.folder.parent / "actual trees"
        real_trees.mkdir()
        (self.folder.parent / "worktrees").symlink_to(real_trees)

        async def edit(agent, tree, prompt, folder, tests):
            self.assertEqual(tree, folder.parent / "worktrees" / folder.name)
            self.assertEqual((tree / "tracked").read_text(), "base")
            self.assertFalse((tree / "private").exists())
            (tree / "tracked").write_text("worker")
            (tree / "new file").write_bytes(b"\x00binary")
            return str(uuid4()), "Edited two files."

        self.worker.side_effect = edit
        check = [
            sys.executable,
            "-c",
            "from pathlib import Path; print(Path('tracked').read_text())",
        ]
        await self.start(check)
        report = jobs.read_job(self.folder.name)
        self.assertEqual(report["status"], "review", report)
        link = jobs.read_json(
            self.folder.parent / f"claude-{report['session_id']}.json"
        )
        self.assertEqual(link["run_id"], self.folder.name)
        self.assertEqual(link["report"], (self.folder / "report.json").as_uri())
        self.assertEqual(set(report["changed"]), {"tracked", "new file"})
        self.assertEqual(report["base"], workspace.revision(self.repo))
        self.assertNotEqual(report["branch"], "main")
        self.assertEqual(Path(report["tests"][0]["log"]).read_text(), "worker\n")
        tree = Path(report["worktree"])
        workspace.git(tree, "apply", "--cached", report["patch"])
        self.assertEqual(workspace.git(tree, "show", ":tracked"), b"worker")
        self.assertEqual(workspace.git(tree, "show", ":new file"), b"\x00binary")
        self.assertEqual(workspace.git(self.repo, "show", ":tracked"), b"staged parent")
        self.assertEqual((self.repo / "tracked").read_text(), "dirty parent")
        self.assertEqual((self.repo / "private").read_text(), "only in parent")
        self.assertFalse((self.repo / "new file").exists())

    def test_index_survives_reversed_edit_and_nested_repo_is_flagged(self):
        (self.repo / "tracked").write_text("base")
        nested = self.repo / "other repo"
        nested.mkdir()
        workspace.git(nested, "init", "-b", "main")
        (nested / "inner").write_text("nested repo")
        base = workspace.revision(self.repo)
        review = workspace.review(self.repo, base, self.folder)
        self.assertEqual(review["unrepresented"], ["other repo/"])
        self.assertEqual(review["changed"].count("tracked"), 1)
        target = self.folder.parent / "replay"
        workspace.git(self.repo, "worktree", "add", "--detach", str(target), base)
        for name, content in (("staged", b"staged parent"), ("unstaged", b"base")):
            workspace.git(target, "apply", "--cached", review["patches"][name])
            self.assertEqual(workspace.git(target, "show", ":tracked"), content)
        workspace.git(target, "apply", "--cached", review["patches"]["untracked"])
        self.assertEqual(workspace.git(target, "show", ":private"), b"only in parent")

    def test_deleted_then_replaced_path_is_reviewed_once(self):
        workspace.git(self.repo, "restore", "--staged", "tracked")
        workspace.git(self.repo, "rm", "--cached", "tracked")
        (self.repo / "link").symlink_to("missing target")
        base = workspace.revision(self.repo)
        review = workspace.review(self.repo, base, self.folder)
        self.assertEqual(review["changed"].count("tracked"), 1)
        target = self.folder.parent / "replay"
        workspace.git(self.repo, "worktree", "add", "--detach", str(target), base)
        workspace.git(target, "apply", "--cached", review["patch"])
        self.assertEqual(workspace.git(target, "show", ":tracked"), b"dirty parent")
        self.assertEqual(workspace.git(target, "show", ":link"), b"missing target")

    async def test_missing_runner_continues_tests_and_desktop_review(self):
        self.worker.return_value = str(uuid4()), "Ready for review"
        with patch(
            "desktop.show_worker", return_value={"status": "open_requested"}
        ) as show:
            await self.start(
                [".venv/bin/pytest"],
                [sys.executable, "-c", "pass"],
                desktop=True,
                goal="Pass checks",
                max_attempts=2,
            )
        self.worker.assert_awaited_once()
        result = jobs.read_job(self.folder.name)
        self.assertEqual(result["status"], "tests_failed", result)
        self.assertNotIn("current_test", result)
        failed, passed = result["tests"]
        self.assertIsNone(failed["exit_code"])
        self.assertFalse(failed["timed_out"])
        self.assertIn(".venv/bin/pytest", failed["error"])
        self.assertIn(failed["error"], Path(failed["log"]).read_text())
        self.assertEqual(passed["exit_code"], 0)
        show.assert_awaited_once()

    async def test_verification_artifacts_are_not_worker_edits(self):
        self.worker.return_value = str(uuid4()), "No edits"
        await self.start([sys.executable, "-c", "open('generated', 'w').close()"])
        report = jobs.read_job(self.folder.name)
        self.assertEqual(report["status"], "no_changes", report)
        self.assertEqual(report["changed"], [])
        self.assertEqual(report["verification_changed"], ["generated"])
        self.assertEqual(Path(report["patch"]).read_bytes(), b"")

    async def test_completed_check_stops_its_background_helper(self):
        helper = """import fcntl, time
lock = open('helper.lock', 'w')
fcntl.flock(lock, fcntl.LOCK_EX)
print('ready', flush=True)
time.sleep(5)"""
        runner = """import subprocess, sys
child = subprocess.Popen([sys.executable, '-c', sys.argv[1]], stdout=subprocess.PIPE)
assert child.stdout.readline()"""
        result = await workspace.verify(
            self.repo, [sys.executable, "-c", runner, helper], self.folder / "check.log"
        )
        self.assertEqual(result["exit_code"], 0)
        with (self.repo / "helper.lock").open() as lock:
            async with asyncio.timeout(2):
                while True:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        await asyncio.sleep(0.01)

    async def test_cancelling_a_test_preserves_worker_and_verification_edits(self):
        async def edit(agent, tree, *args):
            (tree / "tracked").write_text("worker")
            return str(uuid4()), "Done"

        self.worker.side_effect = edit
        job = self.start(
            [
                sys.executable,
                "-c",
                """from pathlib import Path
import time
Path('tracked').write_text('tester')
Path('started').touch()
time.sleep(10)""",
            ]
        )
        tree = self.folder.parent / "worktrees" / self.folder.name
        async with asyncio.timeout(4):
            while not (tree / "started").exists():
                await asyncio.sleep(0.01)
        result = await jobs.wait_job(self.folder.name, 3, cancel=True)
        await job
        self.assertEqual(result["status"], "cancelled", result)
        self.assertNotIn("current_test", result)
        self.assertEqual(result["verification_changed"], ["started", "tracked"])
        self.assertEqual(result["changed"], ["tracked"])
        self.assertEqual((tree / "tracked").read_text(), "tester")
        workspace.git(tree, "apply", "--cached", result["patch"])
        self.assertEqual(workspace.git(tree, "show", ":tracked"), b"worker")

    async def test_worker_branch_change_prevents_verification(self):
        async def switch(agent, tree, *args):
            workspace.git(tree, "switch", "-c", "wrong")
            (tree / "partial").touch()
            return str(uuid4()), "Done"

        self.worker.side_effect = switch
        with redirect_stderr(io.StringIO()):
            await self.start([sys.executable, "-c", "pass"])
        report = jobs.read_job(self.folder.name)
        self.assertEqual(report["status"], "failed", report)
        self.assertIn("wrong", report["error"])
        self.assertEqual(report["changed"], ["partial"])
        self.assertEqual(report["tests"], [])
        self.assertFalse((self.folder / "test-1.log").exists())

    async def test_test_branch_change_stops_remaining_tests(self):
        self.worker.return_value = str(uuid4()), "Done"
        with redirect_stderr(io.StringIO()):
            await self.start(
                ["git", "switch", "-c", "wrong"],
                [sys.executable, "-c", "pass"],
                goal="Pass checks",
                max_attempts=2,
            )
        report = jobs.read_job(self.folder.name)
        self.assertEqual(report["status"], "failed", report)
        self.assertIn("wrong", report["error"])
        self.assertEqual(len(report["tests"]), 1)
        self.worker.assert_awaited_once()

    async def test_failed_snapshot_cannot_override_cancellation(self):
        async def cancel(agent, tree, *args):
            workspace.git(tree, "checkout", "--orphan", "orphan")
            raise asyncio.CancelledError

        self.worker.side_effect = cancel
        await self.start([sys.executable, "-c", "pass"])
        result = jobs.read_job(self.folder.name)
        self.assertEqual(result["status"], "cancelled", result)
        self.assertIn("rev-parse", result["review_error"])
        self.assertIn("fatal", result["review_error"])

    async def test_test_failure_overrides_worker_summary(self):
        self.worker.return_value = str(uuid4()), "All tests passed"
        failing = [sys.executable, "-c", "raise SystemExit(7)"]
        await self.start(failing, [sys.executable, "-c", "pass"])
        result = await jobs.wait_job(self.folder.name, 0)
        self.assertEqual(result["status"], "tests_failed", result)
        self.assertEqual([test["exit_code"] for test in result["tests"]], [7, 0])

    async def test_cancel_keeps_partial_edits_and_review_patch(self):
        started = asyncio.Event()

        async def hold(agent, tree, *args):
            (tree / "tracked").write_text("partial")
            started.set()
            await asyncio.Event().wait()

        self.worker.side_effect = hold
        job = self.start([sys.executable, "-c", "pass"])
        await asyncio.wait_for(started.wait(), 2)
        report = await jobs.wait_job(self.folder.name, 2, cancel=True)
        await asyncio.wait_for(job, 2)
        self.assertEqual(report["status"], "cancelled", report)
        self.assertEqual(report["changed"], ["tracked"])
        self.assertTrue(Path(report["patch"]).is_file())
        self.assertEqual(report["tests"], [])

    def test_running_report_without_a_worker_is_not_live(self):
        self.assertEqual(jobs.read_job(self.folder.name)["status"], "running")
        self.lock.close()
        self.assertEqual(jobs.read_job(self.folder.name)["status"], "failed")
