"""Native Windows storage, executable resolution and worker tree lifetime."""

import json
import msvcrt
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pywintypes
import win32api
import win32con
import win32file
import win32job
import win32security


def check_access(path):
    """Reject state shared with accounts other than the user, SYSTEM or administrators."""
    try:
        descriptor = win32security.GetFileSecurity(
            str(path),
            win32security.OWNER_SECURITY_INFORMATION
            | win32security.DACL_SECURITY_INFORMATION,
        )
        token = win32security.OpenProcessToken(
            win32api.GetCurrentProcess(), win32con.TOKEN_QUERY
        )
        try:
            user = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
        finally:
            token.Close()
        sid = win32security.ConvertSidToStringSid
        allowed = {sid(user), "S-1-5-18", "S-1-5-32-544"}
        acl = descriptor.GetSecurityDescriptorDacl()
        if acl is not None and sid(descriptor.GetSecurityDescriptorOwner()) in allowed:
            # Python uses OWNER RIGHTS for mode 0700. Only trust it after
            # verifying the actual owner above.
            allowed.add("S-1-3-4")
            for index in range(acl.GetAceCount()):
                header, _, *rest = acl.GetAce(index)
                if (
                    header[0] != win32security.ACCESS_DENIED_ACE_TYPE
                    and sid(rest[-1]) not in allowed
                ):
                    break
            else:
                return
    except pywintypes.error as exc:
        raise PermissionError("Cannot verify Agentelier permissions") from exc
    raise PermissionError("Expected a private Agentelier path")


def exclusive_file(path, create):
    disposition = {
        None: win32con.OPEN_ALWAYS,
        True: win32con.CREATE_NEW,
        False: win32con.OPEN_EXISTING,
    }[create]
    try:
        handle = win32file.CreateFile(
            str(path),
            win32con.GENERIC_READ,
            0,
            None,
            disposition,
            win32con.FILE_ATTRIBUTE_NORMAL,
            None,
        )
    except pywintypes.error as exc:
        if exc.winerror == 32:
            raise BlockingIOError("Relay lock is held") from exc
        if exc.winerror in (2, 3):
            raise FileNotFoundError(path) from exc
        raise OSError(exc.strerror) from exc
    return os.fdopen(
        msvcrt.open_osfhandle(handle.Detach(), os.O_RDONLY | os.O_BINARY), "rb"
    )


def command(name, *args, cwd=None):
    # Windows may execute batch files through cmd.exe even with shell=False.
    # Run an npm-installed CLI's declared entry point directly with Node.
    if cwd and os.path.dirname(name) and not os.path.isabs(name):
        name = os.path.join(cwd, name)
    binary = shutil.which(name)
    if not binary:
        raise FileNotFoundError(f"Executable not found: {name}")
    file = Path(binary).absolute()
    if file.suffix.lower() in (".cmd", ".bat"):
        package = {
            "codex": "@openai/codex",
            "claude": "@anthropic-ai/claude-code",
            "copilot": "@github/copilot",
            "npm": "npm",
            "npx": "npm",
            "pnpm": "pnpm",
        }.get(file.stem.lower())
        node = shutil.which("node.exe")
        if package and node:
            root = file.parent / "node_modules" / package
            try:
                spec = json.loads((root / "package.json").read_bytes())["bin"]
                entry = root / (
                    spec if isinstance(spec, str) else spec[file.stem.lower()]
                )
                if entry.is_file():
                    return [node, str(entry), *args]
            except (KeyError, ValueError, TypeError, OSError):
                pass
        raise OSError(f"Use a native executable or an explicit interpreter for {name}")
    return [str(file), *args]


def supervise(argv):
    # Join before spawning, so even a short-lived child cannot escape cleanup.
    job = win32job.CreateJobObject(None, os.urandom(16).hex())
    kind = win32job.JobObjectExtendedLimitInformation
    limits = win32job.QueryInformationJobObject(job, kind)
    limits["BasicLimitInformation"]["LimitFlags"] |= (
        win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    )
    win32job.SetInformationJobObject(job, kind, limits)
    win32job.AssignProcessToJobObject(job, win32api.GetCurrentProcess())
    # Let process teardown close the last handle after the exit code is set.
    job.Detach()
    return subprocess.call(argv)


def connect_sidecar(root):
    """Authenticate both ends with a per-launch key stored only in private state."""
    from multiprocessing import AuthenticationError
    from multiprocessing.connection import Client
    from runtime import require_private
    import stat

    path = root / "agy-pipe.json"
    require_private(path, stat.S_ISREG)
    try:
        info = json.loads(path.read_bytes())
        if not info["address"].startswith("\\\\.\\pipe\\"):
            raise ValueError
        return Client(
            info["address"], family="AF_PIPE", authkey=bytes.fromhex(info["key"])
        )
    except (AuthenticationError, EOFError, ValueError, KeyError, TypeError) as exc:
        raise OSError("Cannot authenticate Antigravity sidecar") from exc


def serve_sidecar(root, dispatch):
    from multiprocessing import AuthenticationError
    from multiprocessing.connection import Listener
    from jobs import write_json

    try:
        lock = exclusive_file(root / "agy.lock", None)
    except BlockingIOError:
        return
    key = os.urandom(32)
    path = root / "agy-pipe.json"
    with lock, Listener(family="AF_PIPE", authkey=key) as listener:
        write_json(path, {"address": listener.address, "key": key.hex()})
        try:
            while True:
                try:
                    with listener.accept() as peer:
                        if not peer.poll(2):
                            continue
                        # Only use bounded bytes. Connection.recv would unpickle input.
                        try:
                            result = dispatch(peer.recv_bytes(32).decode("ascii"))
                        except (ValueError, OSError, TypeError, AttributeError):
                            result = {
                                "status": "invalid",
                                "error": "Missing or unsafe desktop packet.",
                            }
                        peer.send_bytes(json.dumps(result).encode())
                except (AuthenticationError, EOFError, OSError):
                    continue
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(supervise(sys.argv[1:]))
