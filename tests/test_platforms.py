"""Cross-process handovers, native launch routing and Windows transport checks."""

import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import agy_desktop
import desktop
import jobs
import launchers
import runtime
from packets import context_page


class PlatformTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(
            patch.dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home))
        )
        self.repo = self.home / "Project with spaces"
        self.repo.mkdir()
        self.session = str(uuid4())

    async def test_handover_survives_the_launching_process(self):
        logs = (
            self.home
            / ".gemini"
            / "antigravity"
            / "brain"
            / self.session
            / ".system_generated/logs"
        )
        logs.mkdir(parents=True)
        (logs / "transcript.jsonl").write_text(
            json.dumps(
                {
                    "type": "USER_INPUT",
                    "source": "USER_EXPLICIT",
                    "content": "Inspect λ and stop",
                }
            ),
            encoding="utf-8",
        )
        launcher = """import jobs,sys
report=jobs.launch('handover','codex',sys.argv[1],source='agy',source_session=sys.argv[2],
    summary='Reproduce',next_steps='Check',source_dir='',related=[],desktop=False)
print(report['id'],flush=True)"""
        run_id = subprocess.check_output(
            [sys.executable, "-c", launcher, str(self.repo), self.session],
            cwd=Path(jobs.__file__).parent,
            text=True,
            timeout=15,
        ).strip()
        report = await jobs.wait_job(run_id, 15)
        self.assertEqual(report["status"], "prepared", report)
        brief = json.loads(context_page(run_id, "brief", 0)["content"])
        self.assertEqual(brief["highlights"][0]["text"], "Inspect λ and stop")
        self.assertEqual(Path(brief["workspace"]), self.repo)
        self.assertNotIn("session_id", report)
        # The report can finish before the background process closes the log.
        async with asyncio.timeout(5):
            while True:
                try:
                    with runtime.file_lock(agy_desktop.packet_dir(run_id) / "active"):
                        break
                except BlockingIOError:
                    await asyncio.sleep(0.02)

    def test_native_launchers_pass_paths_literally(self):
        for system in ("win32", "linux"):
            with (
                self.subTest(system=system),
                patch.object(sys, "platform", system),
                patch.dict(
                    os.environ,
                    AGENTELIER_GROK_APP="My Grok",
                    AGENTELIER_AGY_APP="My AGY",
                ),
            ):
                self.assertEqual(launchers.antigravity(), ["My AGY"])
                first, second = launchers.grok(self.repo, "cursor://example")
                self.assertEqual(
                    first, ["My Grok", "--classic", "--new-window", str(self.repo)]
                )
                self.assertEqual(second, ["My Grok", "--open-url", "cursor://example"])

    def test_persistent_window_outlives_the_launch_request(self):
        with patch("launchers.subprocess.Popen") as popen:
            process = popen.return_value
            process.wait.side_effect = [subprocess.TimeoutExpired("app", 1), 0]
            launchers.start_app([sys.executable])
            process.kill.assert_not_called()
            process.terminate.assert_not_called()

    async def test_windows_requests_existing_sessions(self):
        with (
            patch.object(sys, "platform", "win32"),
            patch.object(os, "startfile", create=True) as open_uri,
            patch("desktop.show_codex"),
            patch("desktop.command", side_effect=lambda *args: list(args)),
            patch("desktop.subprocess.run") as run,
            patch.object(subprocess, "CREATE_NEW_CONSOLE", 16, create=True),
        ):
            result = await desktop.reopen("codex", self.session, self.repo)
            self.assertEqual(result["status"], "open_requested")
            open_uri.assert_called_once_with("codex://threads/" + self.session)
            result = await desktop.reopen("claude", self.session, self.repo)
            self.assertEqual(result["status"], "open_requested")
            self.assertEqual(
                run.call_args.args[0], ["claude", "--desktop", "--resume", self.session]
            )
            self.assertEqual(run.call_args.kwargs["cwd"], self.repo)
            open_uri.side_effect = OSError("no handler")
            self.assertEqual(
                (await desktop.reopen("codex", self.session, self.repo))["status"],
                "unavailable",
            )

    @unittest.skipUnless(os.name == "nt", "Windows state permissions")
    def test_windows_rejects_shared_state(self):
        import stat
        import win32con
        import win32security as security

        state = agy_desktop.state_root()
        runtime.require_private(state, stat.S_ISDIR)
        flags = security.DACL_SECURITY_INFORMATION
        descriptor = security.GetFileSecurity(str(state), flags)
        acl = descriptor.GetSecurityDescriptorDacl()
        acl.AddAccessAllowedAce(
            security.ACL_REVISION,
            win32con.GENERIC_READ,
            security.CreateWellKnownSid(security.WinWorldSid),
        )
        descriptor.SetSecurityDescriptorDacl(True, acl, False)
        security.SetFileSecurity(str(state), flags, descriptor)
        with self.assertRaises(PermissionError):
            runtime.require_private(state, stat.S_ISDIR)

    @unittest.skipUnless(os.name == "nt", "Windows npm launcher")
    def test_windows_does_not_pass_command_arguments_through_cmd(self):
        root = self.repo / "node_modules/@openai/codex"
        root.mkdir(parents=True)
        (root / "package.json").write_text(json.dumps({"bin": {"codex": "index.js"}}))
        (root / "index.js").touch()
        for name in ("node.exe", "codex.cmd", "other.bat"):
            (self.repo / name).touch()
        argument = 'A & B | %PATH% "quoted"'
        with patch.dict(os.environ, PATH=str(self.repo)):
            self.assertEqual(
                runtime.command("codex", argument),
                [
                    str(self.repo / "node.exe"),
                    str(root / "index.js"),
                    argument,
                ],
            )
            with self.assertRaises(OSError):
                runtime.command("other.bat", argument)

    @unittest.skipUnless(os.name == "nt", "Windows private named pipe")
    async def test_windows_sidecar_reserves_a_single_launch(self):
        folder = agy_desktop.state_root() / uuid4().hex
        folder.mkdir(mode=0o700)
        jobs.write_json(
            folder / "desktop.json", dict(target="agy", prompt="Brief", title="Test")
        )
        script = """from sidecars.relay import listen
import sys
def launch(prompt,title):
    assert prompt=='Brief' and title=='Test'
    assert not getattr(launch, 'called', False)
    launch.called = True
    return {'status':'spawned','session_id':sys.argv[1]}
listen.launch=launch
listen.serve()
"""
        with subprocess.Popen(
            [sys.executable, "-c", script, self.session], cwd=Path(jobs.__file__).parent
        ) as proc:
            try:
                async with asyncio.timeout(10):
                    while not (folder.parent / "agy-pipe.json").exists():
                        self.assertIsNone(proc.poll())
                        await asyncio.sleep(0.05)
                result, duplicate = await asyncio.gather(
                    agy_desktop.open_agy(folder.name), agy_desktop.open_agy(folder.name)
                )
                self.assertEqual(result, duplicate)
                self.assertEqual(
                    result, {"status": "spawned", "session_id": self.session}
                )
            finally:
                proc.terminate()
        self.assertEqual(await agy_desktop.open_agy(folder.name), result)
