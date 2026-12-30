"""Resolve native desktop entry points without sending user text through a shell."""

import os
import shutil
import sys
import subprocess
import threading
from pathlib import Path


def application(name, *binaries):
    override = os.environ.get(f"AGENTELIER_{name}_APP")
    if override:
        return override
    if sys.platform == "win32":
        roots = (
            [Path(os.environ["LOCALAPPDATA"]) / "Programs"]
            if "LOCALAPPDATA" in os.environ
            else []
        )
        roots.extend(
            Path(os.environ[k])
            for k in ("ProgramFiles", "ProgramW6432")
            if k in os.environ
        )
        for binary in binaries:
            for root in roots:
                path = root / binary / (binary + ".exe")
                if path.is_file():
                    return str(path)
        binaries = [binary + ".exe" for binary in binaries]
    for binary in binaries:
        if path := shutil.which(binary):
            return path
    return binaries[0]


def start_app(args, *, env=None):
    """Some desktop executables stay alive for the lifetime of the app."""
    if os.name == "nt":
        from windows import command

        args = command(*args)
    process = subprocess.Popen(
        args,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=os.name != "nt",
    )
    try:
        if process.wait(timeout=1):
            raise OSError("Desktop launcher rejected the request")
    except subprocess.TimeoutExpired:
        # Keep the application running even after the job returns its report.
        threading.Thread(target=process.wait, daemon=True).start()


def antigravity():
    if sys.platform == "darwin":
        return ["/usr/bin/open", "-g", "-b", "com.google.antigravity"]
    return [
        application("AGY", "Antigravity" if sys.platform == "win32" else "antigravity")
    ]


def grok(repo, url):
    if sys.platform == "darwin":
        app = Path("/Applications/Grok Build.app")
        if not app.exists():
            app = Path.home() / "Applications" / app.name
        launcher = str(app / "Contents/Resources/app/bin/grok-build")
        link = ["/usr/bin/open", "-a", str(app), url]
    else:
        launcher = (
            application("GROK", "Grok Build", "Cursor")
            if sys.platform == "win32"
            else application("GROK", "grok-build", "cursor")
        )
        link = [launcher, "--open-url", url]
    return [launcher, "--classic", "--new-window", str(repo)], link
