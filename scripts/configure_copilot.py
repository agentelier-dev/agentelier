"""Configure only the installed Copilot plugin's POSIX server and handover hook."""

import argparse
import json
import os
import shlex
from pathlib import Path
from tempfile import TemporaryDirectory

from desktop_tools import desktop_tools

SOURCE = Path(__file__).resolve().parents[1] / "plugins/agentelier"
MCP = "mcp.json"
HOOKS = "com.github.copilot/hooks/hooks.json"


def launchers(search: str | None = None) -> dict[str, bytes]:
    files = {name: (SOURCE / name).read_bytes() for name in (MCP, HOOKS)}
    if search is None:
        return files

    mcp = json.loads(files[MCP])
    relay = mcp["mcpServers"]["relay"]
    # Copilot can look up the initial command before applying the server's PATH.
    # Use the system env utility to resolve uv with the configured directories.
    relay["args"].insert(0, relay["command"])
    relay["command"] = "env"
    relay.setdefault("env", {})["PATH"] = search
    hooks = json.loads(files[HOOKS])
    hook = hooks["hooks"]["preToolUse"][0]
    hook["bash"] = f"PATH={shlex.quote(search)} " + hook["bash"]
    return {
        name: (json.dumps(data, indent=2) + "\n").encode()
        for name, data in ((MCP, mcp), (HOOKS, hooks))
    }


def configure(marketplace: str, restore: bool):
    home = Path(os.environ.get("COPILOT_HOME") or Path.home() / ".copilot")
    if not home.is_absolute():
        raise ValueError("COPILOT_HOME must be absolute.")
    folder = home.resolve() / "installed-plugins" / marketplace / "agentelier"
    for name in ("plugin.json", MCP, HOOKS):
        path = folder / name
        if path.resolve() != path or not path.is_file():
            raise ValueError(f"Expected an installed file without symlinks at {path}.")
    if (folder / "plugin.json").read_bytes() != (SOURCE / "plugin.json").read_bytes():
        raise ValueError("Use the checkout matching your installed Agentelier release.")

    current = {name: (folder / name).read_bytes() for name in (MCP, HOOKS)}
    original = launchers()
    if current != original:
        prior = (
            json.loads(current[MCP])["mcpServers"]["relay"].get("env", {}).get("PATH")
        )
        if not isinstance(prior, str) or current != launchers(prior):
            raise ValueError(
                "Found local launcher edits. Leaving both files unchanged."
            )
    updated = original if restore else launchers(desktop_tools()[1])
    if current == updated:
        return
    with TemporaryDirectory(dir=folder) as temp:
        stage = Path(temp)
        for name, data in updated.items():
            file = stage / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
            file.chmod(0o600)
        if any((folder / name).read_bytes() != data for name, data in current.items()):
            raise ValueError("Installation changed during setup. Run setup again.")
        (stage / MCP).replace(folder / MCP)
        try:
            (stage / HOOKS).replace(folder / HOOKS)
        except OSError:
            (stage / MCP).write_bytes(current[MCP])
            (stage / MCP).replace(folder / MCP)
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--restore", action="store_true", help="Restore shipped launchers."
    )
    parser.add_argument(
        "--marketplace", choices=("agentelier", "awesome-copilot"), default="agentelier"
    )
    args = parser.parse_args()
    if os.name != "posix":
        parser.error("Use this setup only on macOS and Linux.")
    try:
        configure(args.marketplace, args.restore)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        parser.error(str(error))
    print(
        "Agentelier launchers restored."
        if args.restore
        else "Agentelier launchers configured."
    )
    print("Restart Copilot and check Customize → Installed → relay.")
