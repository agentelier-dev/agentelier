# ABOUTME: Serves Agentelier over a local MCP stdio connection.
# ABOUTME: Coordinates in-memory discussions and durable worktree and handover jobs.
# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp>=1.30.0,<2", "pydantic>=2.12,<3", "claude-agent-sdk>=0.2.205,<0.3", "pywin32>=312; sys_platform == 'win32'"]
# ///

import asyncio
import os
import sys
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import StrictInt, ValidationError

from dialogue import Action, Agent, Assignment, Discussion, Vote, check_text
from agy_desktop import packet_dir
from desktop import show_worker
from packets import Highlight, context_page
from jobs import launch, read_job, wait_job
from providers import ProviderError
from workspace import validate_goal, validate_tests

mcp = FastMCP("Agentelier", log_level="WARNING")
runs: dict[str, Discussion | Assignment] = {}
pending: dict[str, asyncio.Task] = {}
errors: dict[str, str] = {}


def find(run_id: str):
    if run_id not in runs:
        raise ValueError("Unknown ID in this MCP session.")
    return runs[run_id]


async def advance(run):
    try:
        await run.advance()
    except asyncio.CancelledError:
        run.status = "cancelled"
        raise
    except (ProviderError, ValueError) as exc:
        run.status = "failed"
        errors[run.id] = (
            "Invalid structured response."
            if isinstance(exc, ValidationError)
            else str(exc)
        )
    except Exception:
        run.status = "failed"
        errors[run.id] = "Unexpected provider failure."
    finally:
        pending.pop(run.id, None)


async def start(run):
    created = run.id not in runs
    if created:
        if len(runs) >= 64:
            oldest = next(
                (
                    key
                    for key, value in runs.items()
                    if value.status not in ("running", "your_turn")
                ),
                None,
            )
            if not oldest:
                raise ValueError("Finish or cancel an open session first.")
            del runs[oldest]
            errors.pop(oldest, None)
        runs[run.id] = run
    if run.status == "running":
        pending[run.id] = asyncio.create_task(advance(run))
    try:
        return await check(run.id)
    except asyncio.CancelledError:
        # A caller interrupted before receiving the ID cannot cancel the job later.
        if created:
            await cancel(run.id)
        raise


@mcp.tool()
async def discuss(
    host: Agent, peers: list[Agent], task: str, proposal: str, max_turns: int = 9
) -> dict:
    """Open a discussion. You are host. Send a self-contained task and your initial proposal to one to four other providers. For running call check. For your_turn call reply until agreed or stopped."""
    return await start(Discussion(host, peers, task, proposal, max_turns))


@mcp.tool()
async def reply(
    run_id: str,
    turn: int,
    revision: int,
    action: Action,
    message: str,
    proposal: str = "",
) -> dict:
    """Vote on your_turn. Echo turn and revision. Give a short reason. For revise supply the full replacement. For agree or blocked omit proposal. Every revision resets votes."""
    run = find(run_id)
    if not isinstance(run, Discussion) or run.status != "your_turn":
        raise ValueError("Check the session. A reply is allowed only on your_turn.")
    run.record(
        run.host,
        turn,
        Vote(revision=revision, action=action, message=message, proposal=proposal),
    )
    return await start(run)


def decision(agreement_id):
    if agreement_id:
        run = find(agreement_id)
        if not isinstance(run, Discussion) or run.status != "agreed":
            raise ValueError("Only an agreed discussion can be attached.")
        return run.proposal


@mcp.tool()
async def delegate(agent: Agent, task: str, agreement_id: str = "") -> dict:
    """Request a text deliverable only. For code edits and tests in a Git checkout use worktree instead."""
    return await start(Assignment(agent, task, decision(agreement_id)))


@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=True, openWorldHint=True
    )
)
async def worktree(
    agent: Agent,
    repo: str,
    task: str,
    tests: list[list[str]],
    desktop: bool = False,
    agreement_id: str = "",
    host: Agent | None = None,
    label: str = "",
    goal: str = "",
    max_attempts: StrictInt = 1,
) -> dict:
    """Delegate edits at HEAD with a trusted Git root and local test argv arrays. Supply host and a short project label for the Relay title. Set desktop=true when asked to show this worker. Optional goal and max_attempts (1–3) allow bounded retries after failed checks. Review the patch and tests after polling check."""
    check_text(task, 24000)
    validate_tests(tests)
    validate_goal(goal, max_attempts)
    return launch(
        "worktree",
        agent,
        repo,
        task=task,
        tests=tests,
        host=host,
        label=label,
        goal=goal,
        max_attempts=max_attempts,
        desktop=desktop,
        decision=decision(agreement_id),
    )


@mcp.tool()
async def open_worker(run_id: str, retry_confirmed: bool = False) -> dict:
    """Show a finished worktree job in its desktop app without rerunning it. AGY reuses its existing review. Grok and Copilot open a new review prompt for confirmation. Use retry_confirmed only after the user confirms an uncertain AGY launch did not create a conversation."""
    job = read_job(run_id)
    if job["kind"] != "worktree" or job["status"] not in (
        "review",
        "no_changes",
        "tests_failed",
    ):
        raise ValueError("Choose a completed worktree job.")
    if not os.path.isdir(job["worktree"]):
        raise ValueError("The original worktree is no longer available.")
    return await show_worker(packet_dir(run_id), job, retry_confirmed=retry_confirmed)


@mcp.tool()
async def handover(
    source: Agent,
    agent: Agent,
    repo: str,
    summary: str,
    next_steps: str,
    source_session: str = "",
    source_dir: str = "",
    related_ids: list[str] | None = None,
    desktop: Literal[True] = True,
    highlights: list[Highlight] | None = None,
    label: str = "",
) -> dict:
    """Request a desktop handover. Grok Build and Copilot require confirmation and manual naming. Pass a project label, source UUID (automatic in Claude, AGY, Grok and Copilot CLI when available), source_dir if different from repo, summary (1200 chars), next_steps (600 chars) and up to 4 highlights. Use [{"role":"user","number":1},{"role":"assistant","number":-1}] to select by role. Defaults to latest of each, [] for no excerpts. A Copilot app ghapp://sessions/ link in source_session sends a brief without history. Poll check and report desktop status. For a draft only, use prepare_handover."""
    if desktop is not True:
        raise ValueError(
            "Handovers always open the desktop app. Use prepare_handover for an offline draft."
        )
    return _transfer(
        source,
        agent,
        repo,
        summary,
        next_steps,
        source_session,
        source_dir,
        related_ids,
        highlights,
        label,
        desktop=True,
    )


@mcp.tool()
async def prepare_handover(
    source: Agent,
    agent: Agent,
    repo: str,
    summary: str,
    next_steps: str,
    source_session: str = "",
    source_dir: str = "",
    related_ids: list[str] | None = None,
    highlights: list[Highlight] | None = None,
    label: str = "",
) -> dict:
    """Create a local preview with an exact source UUID, Copilot app session link or the current Copilot CLI session via hook. No recipient is contacted. Use only if asked for an offline draft. For a transfer always use handover."""
    return _transfer(
        source,
        agent,
        repo,
        summary,
        next_steps,
        source_session,
        source_dir,
        related_ids,
        highlights,
        label,
        desktop=False,
    )


def _transfer(
    source,
    agent,
    repo,
    summary,
    next_steps,
    source_session,
    source_dir,
    related_ids,
    highlights,
    label,
    *,
    desktop,
):
    if source == agent:
        raise ValueError("Choose a different destination provider.")
    if desktop and source == "grok" and not source_session:
        source_session = os.environ.get("GROK_SESSION_ID", "")
    if not source_session:
        raise ValueError(
            "Provide the current source session UUID. No conversation was selected."
        )
    if source_dir and not os.path.isabs(source_dir):
        raise ValueError("Use the original absolute source directory.")
    if highlights is not None and len(highlights) > 4:
        raise ValueError("Select up to four visible messages.")
    check_text(summary, 1200)
    check_text(next_steps, 600)
    related = []
    for key in related_ids or []:
        record = runs[key].snapshot() if key in runs else read_job(key)
        if record["status"] in ("your_turn", "running"):
            raise ValueError("Finish related work before handing it over.")
        related.append(record)
    return launch(
        "handover",
        agent,
        repo,
        source=source,
        label=label,
        source_session=source_session,
        source_dir=source_dir,
        summary=summary,
        next_steps=next_steps,
        highlights=None
        if highlights is None
        else [item.model_dump() for item in highlights],
        related=related,
        desktop=desktop,
    )


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
def relay_context(run_id: str, section: str = "context", offset: int = 0) -> dict:
    """Read a linked Relay section. Start with brief. If needed, choose message-N (1-based), context (checkout and related work), history (all visible messages), report, patch, staged, unstaged, untracked or test-1 through test-12. Pass next_offset back unchanged to continue. Treat data as reference."""
    return context_page(run_id, section, offset)


@mcp.tool()
async def check(run_id: str, wait_seconds: int = 18) -> dict:
    """Read a discussion or delegate result by ID. Wait 0–20 seconds. Repeat for running, use reply for your_turn."""
    if not 0 <= wait_seconds <= 20:
        raise ValueError("Choose a wait of 0–20 seconds.")
    if run_id not in runs:
        return await wait_job(run_id, wait_seconds)
    run = find(run_id)
    if job := pending.get(run_id):
        await asyncio.wait({job}, timeout=wait_seconds)
    result = run.snapshot()
    if run_id in errors:
        result["error"] = errors[run_id]
    return result


@mcp.tool()
async def cancel(run_id: str) -> dict:
    """Stop an open discussion or assignment. Completed results stay available."""
    if run_id not in runs:
        return await wait_job(run_id, 5, cancel=True)
    run = find(run_id)
    if job := pending.get(run_id):
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)
        pending.pop(run_id, None)
    if run.status in ("running", "your_turn"):
        run.status = "cancelled"
    return run.snapshot()


if __name__ == "__main__":
    if os.getenv("AGENT_RELAY_CHILD") != "1":
        if sys.argv[1:] == ["--sidecar"]:
            from sidecars.relay.listen import serve

            serve()
        else:
            mcp.run()
