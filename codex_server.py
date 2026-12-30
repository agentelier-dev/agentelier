# ABOUTME: Opens one local Codex app-server for scoped thread metadata and history calls.
# ABOUTME: Correlates stdio replies with request IDs and closes the process on exit.

import asyncio
import json
from contextlib import asynccontextmanager
from process_env import app_environment
from runtime import command


@asynccontextmanager
async def codex_server():
    proc = await asyncio.create_subprocess_exec(
        *command("codex", "app-server", "--stdio"),
        env=app_environment(),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        limit=64 * 1024 * 1024,
    )
    request_id = 0

    async def request(method, **params):
        nonlocal request_id
        request_id += 1
        payload = {"method": method, "params": params, "id": request_id}
        proc.stdin.write(json.dumps(payload).encode() + b"\n")
        await proc.stdin.drain()
        while line := await proc.stdout.readline():
            if not line.strip():
                continue
            response = json.loads(line)
            if response.get("id") == request_id:
                if "error" in response:
                    raise ValueError("Codex rejected the thread request.")
                return response["result"]
        raise ValueError("Codex app-server stopped before responding.")

    try:
        await request("initialize", clientInfo={"name": "agentelier", "version": "1"})
        proc.stdin.write(b'{"method":"initialized"}\n')
        yield request
    finally:
        proc.stdin.close()
        try:
            await asyncio.wait_for(proc.wait(), 1)
        except TimeoutError:
            proc.kill()
            await proc.wait()
