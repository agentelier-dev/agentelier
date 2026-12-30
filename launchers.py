"""Resolve native desktop entry points without sending user text through a shell."""

import os
import shutil
import sys
import subprocess
import threading
from pathlib import Path


def local_environment():
    """Keep local paths and the display without forwarding shell credentials or remote routing."""
    settings = {
        "HOME": os.getenv("HOME"),
        "PATH": os.getenv("PATH"),
        "SHELL": os.getenv("SHELL"),
        "USER": os.getenv("USER"),
        "LOGNAME": os.getenv("LOGNAME"),
        "LANG": os.getenv("LANG"),
        "LC_ALL": os.getenv("LC_ALL"),
        "LC_CTYPE": os.getenv("LC_CTYPE"),
        "TEMP": os.getenv("TEMP"),
        "TMP": os.getenv("TMP"),
        "TMPDIR": os.getenv("TMPDIR"),
        "APPDATA": os.getenv("APPDATA"),
        "LOCALAPPDATA": os.getenv("LOCALAPPDATA"),
        "PROGRAMDATA": os.getenv("PROGRAMDATA"),
        "USERPROFILE": os.getenv("USERPROFILE"),
        "USERNAME": os.getenv("USERNAME"),
        "SYSTEMROOT": os.getenv("SYSTEMROOT"),
        "WINDIR": os.getenv("WINDIR"),
        "COMSPEC": os.getenv("COMSPEC"),
        "PATHEXT": os.getenv("PATHEXT"),
        "PROGRAMFILES": os.getenv("PROGRAMFILES"),
        "DISPLAY": os.getenv("DISPLAY"),
        "WAYLAND_DISPLAY": os.getenv("WAYLAND_DISPLAY"),
        "XAUTHORITY": os.getenv("XAUTHORITY"),
        "DBUS_SESSION_BUS_ADDRESS": os.getenv("DBUS_SESSION_BUS_ADDRESS"),
        "XDG_CURRENT_DESKTOP": os.getenv("XDG_CURRENT_DESKTOP"),
        "XDG_SESSION_TYPE": os.getenv("XDG_SESSION_TYPE"),
        "XDG_RUNTIME_DIR": os.getenv("XDG_RUNTIME_DIR"),
        "XDG_CACHE_HOME": os.getenv("XDG_CACHE_HOME"),
        "XDG_CONFIG_HOME": os.getenv("XDG_CONFIG_HOME"),
        "XDG_DATA_HOME": os.getenv("XDG_DATA_HOME"),
        "XDG_STATE_HOME": os.getenv("XDG_STATE_HOME"),
    }
    return {name: value for name, value in settings.items() if value is not None}


def desktop_environment():
    settings = local_environment()
    if path := os.getenv("GROK_HOME"):
        settings["GROK_HOME"] = path
    if path := os.getenv("CURSOR_DATA_DIR"):
        settings["CURSOR_DATA_DIR"] = path
    return settings


def application(override, *binaries):
    if override:
        return override
    if sys.platform == "win32":
        roots = []
        if local := os.getenv("LOCALAPPDATA"):
            roots.append(Path(local) / "Programs")
        for root in (os.getenv("ProgramFiles"), os.getenv("ProgramW6432")):
            if root:
                roots.append(Path(root))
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
        application(
            os.getenv("AGENTELIER_AGY_APP"),
            "Antigravity" if sys.platform == "win32" else "antigravity",
        )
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
            application(os.getenv("AGENTELIER_GROK_APP"), "Grok Build", "Cursor")
            if sys.platform == "win32"
            else application(os.getenv("AGENTELIER_GROK_APP"), "grok-build", "cursor")
        )
        link = [launcher, "--open-url", url]
    return [launcher, "--classic", "--new-window", str(repo)], link
