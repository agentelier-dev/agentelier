# ABOUTME: Runs durable, cancellable local worktree and handover jobs outside the MCP process.
# ABOUTME: Stores private progress and results so a different session can pick up a review.

import asyncio
import fcntl
import json
import os
import subprocess
import sys
import threading
import traceback
from pathlib import Path
from uuid import uuid4

from agy_desktop import packet_dir, state_root
from providers import ProviderError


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
        with (folder / "active").open("rb") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                stopped = True
            except BlockingIOError:
                stopped = False
            report = read_json(folder / "report.json")
            if report["status"] == "running" and stopped:
                # We hold the job lock. Store the same failure for linked reports.
                progress(
                    folder,
                    report,
                    status="failed",
                    error="Worker stopped without a final report.",
                )
            return report
    except FileNotFoundError:
        raise ValueError("Unknown Relay job ID.") from None


PROVIDERS = {"claude": "Claude", "codex": "Codex", "agy": "AGY", "grok": "Grok Build"}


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
    # Pass a locked descriptor to the child. No PID inference or lifetime tie to stdio.
    with (folder / "active").open("xb") as lock, (folder / "job.log").open("xb") as log:
        os.fchmod(lock.fileno(), 0o600)
        os.fchmod(log.fileno(), 0o600)
        fcntl.flock(lock, fcntl.LOCK_EX)
        job = subprocess.Popen(
            [sys.executable, "-u", str(Path(__file__).resolve()), folder.name],
            cwd=Path(__file__).parent,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            pass_fds=(lock.fileno(),),
            env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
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
