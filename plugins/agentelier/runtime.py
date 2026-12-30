"""Process groups, private paths and locks used by Relay and its desktop sidecar."""

import asyncio
import os
import signal
import stat
import subprocess
import sys
import time
from contextlib import contextmanager, suppress
from pathlib import Path

if os.name == "nt":
    import windows
else:
    import fcntl


def require_private(path, kind):
    info = path.lstat()
    if not kind(info.st_mode):
        raise PermissionError("Unexpected Agentelier path type")
    if os.name == "nt":
        if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise PermissionError("Unexpected Agentelier reparse point")
        windows.check_access(path)
    elif info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("Expected a private Agentelier path")


@contextmanager
def file_lock(path, *, create=False):
    """Hold until the last duplicate of the open file is closed, including in a child."""
    if os.name == "nt":
        stream = windows.exclusive_file(path, create)
    else:
        stream = path.open("x+b" if create else "rb")
    with stream:
        if os.name != "nt":
            if create:
                os.fchmod(stream.fileno(), 0o600)
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield stream


@contextmanager
def launch_lock(directory, deadline):
    # Keep the same stable lock even while a launch receipt is replaced.
    if os.name == "nt":

        def acquire():
            return windows.exclusive_file(directory / "launch.lock", None)
    else:

        def acquire():
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BaseException:
                os.close(fd)
                raise
            return fd

    while True:
        try:
            lock = acquire()
            break
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise TimeoutError("Desktop launch still in progress") from None
            time.sleep(0.025)
    try:
        yield
    finally:
        if os.name == "nt":
            lock.close()
        else:
            os.close(lock)


def command(*args):
    if os.name == "nt":
        return windows.command(*args)
    return list(args)


async def spawn(*args, **kwargs):
    if os.name == "nt":
        return await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            str(Path(windows.__file__).resolve()),
            *windows.command(*args, cwd=kwargs.get("cwd")),
            creationflags=subprocess.CREATE_NO_WINDOW,
            **kwargs,
        )
    return await asyncio.create_subprocess_exec(*args, start_new_session=True, **kwargs)


def stop_group(process):
    with suppress(ProcessLookupError):
        if os.name == "nt":
            # The supervisor owns a kill-on-close Job Object for all descendants.
            if process.returncode is None:
                process.kill()
        else:
            os.killpg(process.pid, signal.SIGKILL)
