"""Check local Antigravity launchers independently of the desktop's PATH."""

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile


@unittest.skipUnless(os.name == "posix", "POSIX desktop launcher")
class AntigravityInstallTests(unittest.TestCase):
    def test_local_commands_work_without_shell_path_and_archive_stays_portable(self):
        installer = Path(__file__).resolve().parents[1] / "scripts/install_agy.py"
        with TemporaryDirectory() as temp:
            root = Path(temp)
            runtime = root / "Timo's $tools"
            agents = root / "clients"
            unused = root / "unrelated"
            for path in (runtime, agents, unused):
                path.mkdir()
            for path, body in (
                (runtime / "uv", 'printf "%s\\n" "$@"'),
                (agents / "copilot", "exit 0"),
                (
                    agents / "agy",
                    'if [ "$2" = install ]; then /bin/cp -R "$3" "$DEST"; fi',
                ),
            ):
                path.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
                path.chmod(0o700)

            installed = root / "installed"
            env = dict(
                os.environ,
                PATH=os.pathsep.join(map(str, (runtime, agents, unused))),
                DEST=str(installed),
            )
            subprocess.run([sys.executable, installer], env=env, check=True)
            server = json.loads((installed / "mcp_config.json").read_bytes())[
                "mcpServers"
            ]["relay"]
            sidecar = json.loads(
                (installed / "sidecars/relay/sidecar.json").read_bytes()
            )
            hook = json.loads((installed / "hooks.json").read_bytes())["agentelier"][
                "PreToolUse"
            ][0]["hooks"][0]
            minimal = {"PATH": "/usr/bin:/bin"}
            for spec in (server, sidecar):
                args = subprocess.check_output(
                    [spec["command"], *spec["args"]], env=minimal, text=True
                )
                self.assertEqual(args.splitlines(), spec["args"])
            self.assertEqual(
                shutil.which("copilot", path=server["env"]["PATH"]),
                str(agents / "copilot"),
            )
            self.assertNotIn(str(unused), server["env"]["PATH"].split(os.pathsep))
            args = subprocess.check_output(
                ["/bin/sh", "-c", hook["command"]], env=minimal, text=True
            )
            self.assertEqual(args.splitlines()[-1], "./agy_handover.py")

            archive = root / "portable.zip"
            subprocess.run(
                [sys.executable, installer, "--archive", archive], env=env, check=True
            )
            with ZipFile(archive) as package:
                for name in (
                    "hooks.json",
                    "mcp_config.json",
                    "sidecars/relay/sidecar.json",
                ):
                    self.assertNotIn(str(root).encode(), package.read(name))
