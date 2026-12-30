# ABOUTME: Accepts explicit same-user requests inside the Antigravity App sidecar.
# ABOUTME: Reserves each packet once before launching its native agent conversation.

import json
import os
import socketserver
import stat
import subprocess
import sys
import time
from pathlib import Path
from uuid import UUID

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from agy_desktop import (
    RESPONSE_SECONDS,
    SOCKET_NAME,
    UNCERTAIN,
    packet_dir,
    read_receipt,
    same_user,
    state_root,
)  # noqa: E402


from runtime import launch_lock, require_private  # noqa: E402


def launch(prompt, title=None):
    command = ["agentapi", "new-conversation", "--model=flash"]
    if title:
        command.append(f"--title={title}")
    try:
        result = subprocess.run(
            [*command, "--", prompt],
            capture_output=True,
            timeout=15,
            check=True,
        )
        envelope = json.loads(result.stdout)
        if envelope.get("error"):
            return UNCERTAIN
        created = envelope["response"]["newConversation"]
        session_id = created["conversationId"]
        return {
            "status": "spawned",
            "session_id": str(UUID(session_id)),
        }
    except (FileNotFoundError, PermissionError):
        return {"status": "unavailable", "error": "Antigravity could not run agentapi."}
    except (
        OSError,
        subprocess.SubprocessError,
        KeyError,
        TypeError,
        AttributeError,
        ValueError,
    ):
        return UNCERTAIN


def dispatch(packet_id):
    directory = packet_dir(packet_id)
    source = directory / "desktop.json"
    require_private(source, stat.S_ISREG)
    packet = json.loads(source.read_bytes())
    prompt = packet.get("prompt")
    title = packet.get("title")
    if (
        packet.get("target", "agy") != "agy"
        or not isinstance(prompt, str)
        or not prompt.strip()
    ):
        raise ValueError("Invalid Antigravity packet")
    if title is not None and (
        not isinstance(title, str) or any(c in title for c in "\x00\r\n")
    ):
        raise ValueError("Invalid Antigravity title")
    receipt = directory / "agy-receipt.json"
    try:
        with launch_lock(directory, time.monotonic() + RESPONSE_SECONDS):
            try:
                descriptor = os.open(
                    receipt, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
                )
            except FileExistsError:
                return read_receipt(receipt)
            # An interrupted launch leaves a reservation, even if no reply was saved.
            with os.fdopen(descriptor, "w") as stream:
                result = launch(prompt, title)
                if result["status"] != "unavailable":
                    json.dump(result, stream)
            if result["status"] == "unavailable":
                receipt.unlink()
            return result
    except TimeoutError:
        return UNCERTAIN


class Request(socketserver.StreamRequestHandler):
    timeout = 2

    def handle(self):
        if not same_user(self.request):
            return
        try:
            data = self.rfile.readline(34)
            if not data:
                return
            if len(data) != 33 or data[-1:] != b"\n":
                raise ValueError("Invalid message")
            result = dispatch(data[:-1].decode("ascii"))
        except (ValueError, OSError, TypeError, AttributeError):
            result = {"status": "invalid", "error": "Missing or unsafe desktop packet."}
        try:
            self.wfile.write(json.dumps(result).encode() + b"\n")
        except OSError:
            # The receipt is durable even if the caller disconnects.
            pass


def serve():
    if os.name == "nt":
        from windows import serve_sidecar

        serve_sidecar(state_root(), dispatch)
        return
    import fcntl

    os.umask(0o077)
    root = state_root()
    path = root / SOCKET_NAME
    with (root / "agy.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if path.exists():
            require_private(path, stat.S_ISSOCK)
            path.unlink()
        with socketserver.ThreadingUnixStreamServer(str(path), Request) as server:
            path.chmod(0o600)
            try:
                server.serve_forever()
            finally:
                path.unlink(missing_ok=True)


if __name__ == "__main__":
    serve()
