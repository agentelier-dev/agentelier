"""Stage the reviewable, local MCP edition for Anthropic's software directory."""

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "agentelier"
DIRECTORY = ROOT / "scripts" / "claude_directory"


def stage(target: Path):
    # A fresh output directory prevents including old hooks, chats or untracked files.
    target.mkdir(parents=True, exist_ok=False)
    files = {
        "LICENSE": ROOT / "LICENSE",
        ".claude-plugin/plugin.json": DIRECTORY / "plugin.json",
        ".claude-plugin/icon.png": PLUGIN / "assets" / "mark.png",
        ".mcp.json": DIRECTORY / "mcp.json",
        "skills/handover/SKILL.md": DIRECTORY / "handover.md",
    }
    for name in ("lead", "relay"):
        path = f"skills/{name}/SKILL.md"
        files[path] = PLUGIN / path
    for name in (
        "README.md",
        "directory.py",
        "process_env.py",
        "pyproject.toml",
        "uv.lock",
    ):
        files[name] = DIRECTORY / name
    # Deliberately omit the session hook, native transcript readers and other app integrations.
    for name in (
        "agy_desktop",
        "codex_server",
        "copilot",
        "desktop",
        "dialogue",
        "jobs",
        "launchers",
        "packets",
        "prompt_desktop",
        "providers",
        "runtime",
        "server",
        "session_titles",
        "windows",
        "worker",
        "workspace",
    ):
        files[f"{name}.py"] = PLUGIN / f"{name}.py"
    for path, source in files.items():
        dest = target / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "target", type=Path, help="A new directory outside the source tree."
    )
    stage(parser.parse_args().target)
