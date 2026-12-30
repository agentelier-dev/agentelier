# ABOUTME: Runs durable, cancellable local worktree and handover jobs outside the MCP process.
# ABOUTME: Stores private progress and results so a different session can pick up a review.

import asyncio
import json
import os
import subprocess
import sys
import threading
import traceback
from pathlib import Path
from uuid import uuid4

from agy_desktop import packet_dir, state_root
from process_env import job_environment
from providers import ProviderError
from runtime import file_lock


def write_json(path: Path, data):
    tmp = path.with_suffix("." + uuid4().hex)
    with tmp.open("x", encoding="utf-8") as f:
        os.chmod(tmp, 0o600)
        json.dump(data, f, ensure_ascii=False, indent=2)
    tmp.replace(path)


def read_json(path: Path):
    return json.loads(path.read_bytes())


def progress(folder, report, **fields):
    report.update(fields)
    write_json(folder / "report.json", report)


def read_job(run_id):
    try:
        folder = packet_dir(run_id)
        try:
            with file_lock(folder / "active"):
                report = read_json(folder / "report.json")
                if report["status"] == "running":
                    progress(
                        folder,
                        report,
                        status="failed",
                        error="Worker stopped without a final report.",
                    )
                return report
        except BlockingIOError:
            return read_json(folder / "report.json")
    except FileNotFoundError:
        raise ValueError("Unknown Relay job ID.") from None


PROVIDERS = {
    "claude": "Claude",
    "codex": "Codex",
    "agy": "AGY",
    "grok": "Grok Build",
    "copilot": "Copilot",
}


def session_title(kind, target, origin, host=None, label=""):
    """Keep the sidebar searchable even when the checkout has a generated name."""
    project = label.strip() or origin.name or "Project"
    if len(project) > 60 or not project.isprintable():
        if label:
            raise ValueError(
                "Use a single-line project label of at most 60 characters."
            )
        project = "Project"
    route = PROVIDERS[target]
    if host:
        route = f"{PROVIDERS[host]} → {route}"
    role = "Worker" if kind == "worktree" else "Handover"
    return f"Relay · {project} · {route} · {role}"


def launch(kind: str, agent: str, repo: str, *, host=None, label="", **options):
    if os.environ.get("AGENT_RELAY_CHILD"):
        raise ValueError("Workers cannot launch nested jobs.")
    origin = Path(repo).expanduser()
    if not origin.is_absolute() or not origin.is_dir():
        raise ValueError("Use the existing absolute path of the project.")
    if not Path(__file__).is_file():
        raise ValueError(
            "Relay was updated. Start a fresh chat before launching another job."
        )
    title = session_title(kind, agent, origin, host or options.get("source"), label)
    folder = state_root() / uuid4().hex
    folder.mkdir(mode=0o700)
    write_json(folder / "request.json", options)
    report = dict(
        id=folder.name,
        kind=kind,
        agent=agent,
        title=title,
        desktop_requested=options["desktop"],
        repo=str(origin.resolve()),
        status="running",
        stage="starting",
        log=str(folder / "job.log"),
    )
    write_json(folder / "report.json", report)
    # Inherit the empty locked file as stdin. The child retains the lock even
    # after this MCP process exits, without passing a PID or a Unix-only fd list.
    with (
        file_lock(folder / "active", create=True) as lock,
        (folder / "job.log").open("xb") as log,
    ):
        if os.name != "nt":
            os.fchmod(log.fileno(), 0o600)
        job = subprocess.Popen(
            [sys.executable, "-u", str(Path(__file__).resolve()), folder.name],
            cwd=Path(__file__).parent,
            stdin=lock,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=os.name != "nt",
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            env=job_environment(),
        )
        threading.Thread(target=job.wait, daemon=True).start()
    return report


async def wait_job(run_id, seconds, *, cancel=False):
    loop = asyncio.get_running_loop()
    until = loop.time() + seconds
    report = read_job(run_id)
    if cancel and report["status"] == "running":
        (packet_dir(run_id) / "cancel").touch(mode=0o600)
    while report["status"] == "running" and loop.time() < until:
        await asyncio.sleep(min(0.3, max(0, until - loop.time())))
        report = read_job(run_id)
    return report


async def run(folder):
    from desktop import transfer
    from workspace import work

    report = read_json(folder / "report.json")
    request = read_json(folder / "request.json")
    handler = work if report["kind"] == "worktree" else transfer
    job = asyncio.create_task(handler(folder, report, **request))
    try:
        while not job.done():
            if (folder / "cancel").exists():
                job.cancel()
                break
            await asyncio.wait({job}, timeout=0.25)
        status = await job
        progress(folder, report, status=status, stage="finished")
    except asyncio.CancelledError:
        progress(folder, report, status="cancelled")
    except Exception as exc:
        traceback.print_exc()
        reason = (
            str(exc)
            if isinstance(exc, (ValueError, ProviderError))
            else "See the private job log."
        )
        progress(folder, report, status="failed", error=reason)


if __name__ == "__main__":
    os.umask(0o077)
    asyncio.run(run(packet_dir(sys.argv[1])))
