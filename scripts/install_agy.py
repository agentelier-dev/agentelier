# ABOUTME: Installs Agentelier with the native Antigravity hooks and sidecar.
# ABOUTME: Keeps AGY-only hook metadata separate from the portable Codex manifest.

import argparse
import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory


def configure_desktop(target: Path):
    """Finder and desktop launchers can omit the terminal's executable directories."""
    search = os.pathsep.join(p for p in os.get_exec_path() if os.path.isabs(p))
    uv = shutil.which("uv", path=search)
    if not uv:
        raise SystemExit("Install uv and add its absolute directory to PATH first.")

    # Keep only tool directories and system paths. The sidecar needs the app's
    # own PATH for agentapi, so only the MCP server receives this override.
    directories = [str(Path(uv).parent)]
    for tool in ("git", "codex", "claude", "agy", "grok", "copilot", "node"):
        if executable := shutil.which(tool, path=search):
            directories.append(str(Path(executable).parent))
    directories.extend(("/usr/bin", "/bin", "/usr/sbin", "/sbin"))
    mcp = target / "mcp_config.json"
    config = json.loads(mcp.read_bytes())
    relay = config["mcpServers"]["relay"]
    relay["command"] = uv
    relay.setdefault("env", {})["PATH"] = os.pathsep.join(dict.fromkeys(directories))
    mcp.write_text(json.dumps(config, indent=2) + "\n")

    listener = target / "sidecars/relay/sidecar.json"
    sidecar = json.loads(listener.read_bytes())
    sidecar["command"] = uv
    listener.write_text(json.dumps(sidecar, indent=2) + "\n")

    hooks = target / "hooks.json"
    config = json.loads(hooks.read_bytes())
    hook = config["agentelier"]["PreToolUse"][0]["hooks"][0]
    hook["command"] = shlex.join([uv, *shlex.split(hook["command"])[1:]])
    hooks.write_text(json.dumps(config, indent=2) + "\n")


parser = argparse.ArgumentParser(description="Install Agentelier in Antigravity.")
mode = parser.add_mutually_exclusive_group()
mode.add_argument(
    "--validate-only",
    action="store_true",
    help="Check the package without installing it.",
)
mode.add_argument(
    "--archive",
    type=Path,
    help="Write a validated marketplace ZIP instead of installing locally.",
)
options = parser.parse_args()
if options.archive and options.archive.suffix != ".zip":
    parser.error("--archive expects a .zip file")
plugin = Path(__file__).resolve().parents[1] / "plugins" / "agentelier"

with TemporaryDirectory() as temp:
    target = Path(temp) / "agentelier"
    skip = shutil.ignore_patterns(
        ".DS_Store",
        ".claude-plugin",
        ".cursor-plugin",
        "com.github.copilot",
        ".mcp.json",
        "grok",
        "__pycache__",
        ".ruff_cache",
        "agy",
        "mcp.json",
        "plugin.json",
    )
    shutil.copytree(plugin, target, ignore=skip)
    shutil.copyfile(plugin.parents[1] / "LICENSE", target / "LICENSE")
    shutil.copytree(
        plugin / "agy",
        target,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"),
    )
    if os.name == "posix" and not (options.archive or options.validate_only):
        configure_desktop(target)
    subprocess.run(["agy", "plugin", "validate", str(target), "--strict"], check=True)
    if options.archive:
        archive = shutil.make_archive(
            str(options.archive.with_suffix("")), "zip", target
        )
        subprocess.run(["agy", "plugin", "validate", archive, "--strict"], check=True)
    elif not options.validate_only:
        subprocess.run(["agy", "plugin", "install", str(target)], check=True)
        print(
            "Check Antigravity Desktop > Plugins > Installed > Agentelier. "
            "If Disabled, choose Enable and review the agentelier_relay/relay_context grant. "
            "Check that the MCP tab lists the relay tools."
        )
