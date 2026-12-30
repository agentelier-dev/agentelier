# ABOUTME: Sends one local packet ID to the Antigravity desktop plugin.
# ABOUTME: Distinguishes unavailable transport from a possibly delivered launch.

import asyncio
import ctypes
import json
import os
import re
import socket
import stat
import struct
import time
import sys
from pathlib import Path

from launchers import antigravity, start_app
from process_env import app_environment
from runtime import launch_lock, require_private

STARTUP_SECONDS = 20
RESPONSE_SECONDS = 20
SOCKET_NAME = "agy.sock"
UNCERTAIN = {"status": "uncertain", "error": "Check Antigravity before retrying."}


def state_root() -> Path:
    # Existing packet links and the desktop sidecar share this stable directory.
    root = Path.home() / ".local" / "state" / "agent-relay"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    require_private(root, stat.S_ISDIR)
    return root


def packet_dir(packet_id: str) -> Path:
    if not re.fullmatch("[0-9a-f]{32}", packet_id):
        raise ValueError("Invalid packet ID")
    directory = state_root() / packet_id
    require_private(directory, stat.S_ISDIR)
    return directory


def read_receipt(receipt):
    require_private(receipt, stat.S_ISREG)
    try:
        result = json.loads(receipt.read_bytes())
        if isinstance(result, dict) and result.get("status") in (
            "spawned",
            "uncertain",
        ):
            return result
    except ValueError:
        # A partial receipt can mean a conversation was created without an ack.
        pass
    return UNCERTAIN


def _cached_result(receipt, deadline):
    try:
        with launch_lock(receipt.parent, deadline):
            return read_receipt(receipt)
    except FileNotFoundError:
        return None
    except TimeoutError:
        return UNCERTAIN


def _confirmed_receipt(receipt):
    # Never authorize retrying an in-flight launch, even if it later times out.
    try:
        with launch_lock(receipt.parent, 0):
            if read_receipt(receipt)["status"] == "uncertain":
                return receipt.lstat()
    except (TimeoutError, FileNotFoundError):
        pass
    return None


def same_user(peer) -> bool:
    if hasattr(socket, "SO_PEERCRED"):
        credentials = peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
        return struct.unpack("3i", credentials)[1] == os.getuid()
    # BSD/macOS expose getpeereid in libc, not in Python's socket module.
    uid, gid = ctypes.c_uint(), ctypes.c_uint()
    status = ctypes.CDLL(None).getpeereid(
        peer.fileno(), ctypes.byref(uid), ctypes.byref(gid)
    )
    return status == 0 and uid.value == os.getuid()


async def _connect(path):
    try:
        if os.name == "nt":
            from windows import connect_sidecar

            return await asyncio.to_thread(connect_sidecar, path.parent)
        require_private(path, stat.S_ISSOCK)
        return await asyncio.open_unix_connection(str(path), limit=4096)
    except (FileNotFoundError, ConnectionRefusedError):
        return None


async def _ready(path):
    pair = await _connect(path)
    if pair:
        return pair
    if sys.platform == "darwin":
        launcher = await asyncio.create_subprocess_exec(
            *antigravity(),
            env=app_environment(),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        if await launcher.wait():
            raise OSError("Antigravity did not launch")
    else:
        await asyncio.to_thread(start_app, antigravity(), env=app_environment())
    while True:
        await asyncio.sleep(0.25)
        pair = await _connect(path)
        if pair:
            return pair


async def open_agy(packet_id: str, *, retry_confirmed: bool = False) -> dict:
    """Retry ambiguous delivery only after the user confirms no conversation opened."""
    try:
        directory = packet_dir(packet_id)
        require_private(directory / "desktop.json", stat.S_ISREG)
        receipt = directory / "agy-receipt.json"
        confirmed = _confirmed_receipt(receipt) if retry_confirmed else None
        if not confirmed and receipt.exists():
            result = await asyncio.to_thread(
                _cached_result,
                receipt,
                time.monotonic() + RESPONSE_SECONDS,
            )
            if result:
                return result
    except (OSError, ValueError):
        return {"status": "invalid", "error": "Missing or unsafe desktop packet."}

    try:
        connection = await asyncio.wait_for(
            _ready(directory.parent / SOCKET_NAME), STARTUP_SECONDS
        )
    except (OSError, asyncio.TimeoutError):
        return {"status": "unavailable", "error": "Antigravity sidecar unavailable."}

    deadline = time.monotonic() + RESPONSE_SECONDS
    try:
        if os.name != "nt":
            reader, writer = connection
            if not same_user(writer.get_extra_info("socket")):
                return {"status": "invalid", "error": "Unexpected sidecar owner."}
        if confirmed:
            # Keep the old reservation until connected. Other callers may have
            # replaced it in the meantime, so only clear the exact prior attempt.
            try:
                with launch_lock(directory, 0):
                    current = receipt.lstat()
                    if (
                        os.path.samestat(current, confirmed)
                        and current.st_ctime_ns == confirmed.st_ctime_ns
                    ):
                        receipt.unlink()
            except (TimeoutError, FileNotFoundError):
                pass
        if os.name == "nt":
            connection.send_bytes(packet_id.encode("ascii"))
            if not await asyncio.to_thread(connection.poll, RESPONSE_SECONDS):
                raise TimeoutError
            reply = connection.recv_bytes(4096)
        else:
            writer.write(packet_id.encode("ascii") + b"\n")
            reply = await asyncio.wait_for(reader.readline(), RESPONSE_SECONDS)
        result = json.loads(reply)
        if isinstance(result, dict) and result.get("status") in (
            "spawned",
            "uncertain",
            "unavailable",
            "invalid",
        ):
            return result
    except (OSError, EOFError, ValueError, asyncio.TimeoutError):
        pass
    finally:
        if os.name == "nt":
            connection.close()
        else:
            writer.close()
    # The app can complete a launch and record its ID even if the socket closes.
    try:
        return await asyncio.to_thread(_cached_result, receipt, deadline) or UNCERTAIN
    except OSError:
        return UNCERTAIN
