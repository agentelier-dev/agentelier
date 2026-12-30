"""Find tools for desktop clients without copying the terminal environment."""

import os
import shutil
from pathlib import Path


def desktop_tools() -> tuple[str, str]:
    search = os.pathsep.join(p for p in os.get_exec_path() if os.path.isabs(p))
    uv = shutil.which("uv", path=search)
    if not uv:
        raise SystemExit("Install uv and add its absolute directory to PATH first.")

    directories = [str(Path(uv).parent)]
    for tool in ("git", "codex", "claude", "agy", "grok", "copilot", "node"):
        if executable := shutil.which(tool, path=search):
            directories.append(str(Path(executable).parent))
    directories.extend(("/usr/bin", "/bin", "/usr/sbin", "/sbin"))
    return uv, os.pathsep.join(dict.fromkeys(directories))
