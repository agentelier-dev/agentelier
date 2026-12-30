# ABOUTME: Installs Agentelier skills, MCP server and handover hook for Grok Build Desktop.
# ABOUTME: Replaces only an unmodified local package previously managed by this installer.

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

PLUGIN = Path(__file__).resolve().parents[1] / "plugins" / "agentelier"
RECEIPT = ".agentelier-install.json"


def inventory(folder: Path) -> dict:
    files = {}
    for path in folder.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"Unexpected symlink in {folder}.")
        if (
            path.is_file()
            and path != folder / RECEIPT
            and "__pycache__" not in path.parts
        ):
            files[path.relative_to(folder).as_posix()] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
    return files


def install(root: Path, *, uninstall: bool = False):
    target = root / "agentelier-grok"
    receipt = target / RECEIPT
    if target.is_symlink() or (
        target.exists()
        and (
            not receipt.is_file()
            or inventory(target) != json.loads(receipt.read_text())
        )
    ):
        raise ValueError(
            f"Unmanaged or changed installation. Move {target} aside first."
        )
    if uninstall:
        if target.exists():
            shutil.rmtree(target)
        return
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root.parent) as temp:
        stage = Path(temp) / "agentelier"
        stage.mkdir()
        for file in [
            *PLUGIN.glob("*.py"),
            PLUGIN / "server.py.lock",
            PLUGIN / "README.md",
            PLUGIN.parents[1] / "LICENSE",
        ]:
            shutil.copyfile(file, stage / file.name)
        for folder in (".cursor-plugin", "grok", "skills", "assets"):
            shutil.copytree(
                PLUGIN / folder,
                stage / folder,
                ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"),
            )
        (stage / RECEIPT).write_text(json.dumps(inventory(stage), indent=2))
        backup = Path(temp) / "previous"
        if target.exists():
            target.rename(backup)
        try:
            stage.rename(target)
        except OSError:
            if backup.exists():
                backup.rename(target)
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Install Agentelier in Grok Build Desktop."
    )
    parser.add_argument(
        "--uninstall", action="store_true", help="Remove this local plugin."
    )
    options = parser.parse_args()
    root = Path.home() / ".cursor" / "plugins" / "local"
    try:
        install(root, uninstall=options.uninstall)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(
        "Agentelier removed."
        if options.uninstall
        else f"Installed Agentelier in {root}."
    )
    print(
        "Reload Grok Build and check Customize → Plugins → Installed → Agentelier Grok."
    )
