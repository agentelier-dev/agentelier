"""Verify Copilot's local POSIX setup without using a signed-in client."""

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "plugins/agentelier"
HOOKS = "com.github.copilot/hooks/hooks.json"


@unittest.skipUnless(os.name == "posix", "POSIX desktop launcher")
class CopilotDesktopTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.tools = root / "Dev's $tools"
        self.tools.mkdir()
        uv = self.tools / "uv"
        uv.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
        uv.chmod(0o700)
        self.profile = root / "profile"
        self.plugin = self.profile / "installed-plugins/agentelier/agentelier"
        for name in ("plugin.json", "mcp.json", HOOKS):
            target = self.plugin / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / name, target)

    def configure(self, *args, check=True):
        return subprocess.run(
            [sys.executable, ROOT / "scripts/configure_copilot.py", *args],
            env={"COPILOT_HOME": str(self.profile), "PATH": str(self.tools)},
            capture_output=True,
            check=check,
        )

    def test_existing_install_launches_in_desktop_and_restores_exactly(self):
        self.configure()
        self.configure()
        server = json.loads((self.plugin / "mcp.json").read_bytes())["mcpServers"][
            "relay"
        ]
        minimal = {"PATH": "/usr/bin:/bin"}
        # Resolve the initial program just as a host using its own PATH would.
        command = shutil.which(server["command"], path=minimal["PATH"])
        self.assertIsNotNone(command)
        args = subprocess.check_output(
            [command, *server["args"]], env=minimal | server["env"], text=True
        )
        self.assertEqual(
            args.splitlines(),
            ["run", "--frozen", "--script", "${PLUGIN_ROOT}/server.py"],
        )
        hooks = json.loads((self.plugin / HOOKS).read_bytes())
        hook = hooks["hooks"]["preToolUse"][0]
        args = subprocess.check_output(
            ["/bin/bash", "-c", hook["bash"]],
            env=minimal | {"COPILOT_HOOK_DIR": str(self.plugin)},
            text=True,
        )
        self.assertEqual(args.splitlines()[-1], str(self.plugin / "session.py"))
        self.assertEqual(
            hook["powershell"],
            json.loads((SOURCE / HOOKS).read_bytes())["hooks"]["preToolUse"][0][
                "powershell"
            ],
        )
        self.tools = self.tools.rename(self.tools.with_name("relocated"))
        self.configure()
        self.assertIn(str(self.tools), (self.plugin / "mcp.json").read_text())
        self.configure("--restore")
        for name in ("mcp.json", HOOKS):
            self.assertEqual(
                (self.plugin / name).read_bytes(), (SOURCE / name).read_bytes()
            )

    def test_preserves_local_edits_even_on_restore(self):
        self.configure()
        hook = self.plugin / HOOKS
        hook.write_text('{"hooks": {}}')
        before = (self.plugin / "mcp.json").read_bytes()
        self.assertNotEqual(self.configure("--restore", check=False).returncode, 0)
        self.assertEqual((self.plugin / "mcp.json").read_bytes(), before)
        self.assertEqual(hook.read_text(), '{"hooks": {}}')

    def test_rejects_a_linked_hooks_directory(self):
        hooks = (self.plugin / HOOKS).parent
        moved = hooks.rename(self.profile / "outside")
        hooks.symlink_to(moved, target_is_directory=True)
        self.assertNotEqual(self.configure(check=False).returncode, 0)
        for name in ("mcp.json", HOOKS):
            self.assertEqual(
                (self.plugin / name).read_bytes(), (SOURCE / name).read_bytes()
            )
