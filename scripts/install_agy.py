# ABOUTME: Installs Agentelier with the native Antigravity hooks and sidecar.
# ABOUTME: Keeps AGY-only hook metadata separate from the portable Codex manifest.

import argparse
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

parser = argparse.ArgumentParser(description="Install Agentelier in Antigravity.")
parser.add_argument(
    "--validate-only",
    action="store_true",
    help="Check the package without installing it.",
)
options = parser.parse_args()
plugin = Path(__file__).resolve().parents[1] / "plugins" / "agentelier"

with TemporaryDirectory() as temp:
    target = Path(temp) / "agentelier"
    skip = shutil.ignore_patterns(
        ".claude-plugin",
        ".cursor-plugin",
        ".mcp.json",
        "grok",
        "__pycache__",
        ".ruff_cache",
        "agy",
        "mcp.json",
        "plugin.json",
    )
    shutil.copytree(plugin, target, ignore=skip)
    shutil.copytree(
        plugin / "agy",
        target,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    subprocess.run(["agy", "plugin", "validate", str(target), "--strict"], check=True)
    if not options.validate_only:
        subprocess.run(["agy", "plugin", "install", str(target)], check=True)
        print(
            "Check Antigravity Desktop > Plugins > Installed > Agentelier. "
            "If Disabled, choose Enable and review the agentelier_relay/relay_context grant."
        )
