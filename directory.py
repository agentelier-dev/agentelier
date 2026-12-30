"""Claude directory entry point. Handovers carry an explicit brief, never a transcript."""

import os
from typing import Literal
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

import server
from agy_desktop import packet_dir
from packets import SECTIONS

Destination = Literal["codex", "agy", "grok", "copilot"]
relay = FastMCP("Agentelier", log_level="WARNING")


async def _send(tool, agent, repo, source_session, summary, next_steps, label):
    if str(UUID(source_session)) != source_session.lower():
        raise ValueError("Use the exact Claude Code session UUID.")
    return await tool(
        source="claude",
        agent=agent,
        repo=repo,
        summary=summary,
        next_steps=next_steps,
        source_session=source_session,
        label=label,
    )


async def handover(
    agent: Destination,
    repo: str,
    source_session: str,
    summary: str,
    next_steps: str,
    label: str = "",
) -> dict:
    """Open a user-requested transfer in another desktop app. Share the supplied brief, exact checkout and session reference. Grok Build and GitHub Copilot need confirmation. Poll check for the result."""
    return await _send(
        server.handover, agent, repo, source_session, summary, next_steps, label
    )


async def prepare_handover(
    agent: Destination,
    repo: str,
    source_session: str,
    summary: str,
    next_steps: str,
    label: str = "",
) -> dict:
    """Save a local preview with no recipient. Pass an explicit session ID, a summary of up to 1200 characters and a next step of up to 600."""
    return await _send(
        server.prepare_handover, agent, repo, source_session, summary, next_steps, label
    )


def relay_context(run_id: str, section: str = "brief", offset: int = 0) -> dict:
    """Read an explicit brief or worktree evidence. Sections are brief, patch, staged, unstaged, untracked, or test-1 through test-12. Pass next_offset back unchanged to continue."""
    if section == "brief":
        if (packet_dir(run_id) / "history.json").exists():
            raise ValueError("This edition cannot read transcript-backed briefs.")
    elif section not in {"patch", "staged", "unstaged", "untracked"} and not (
        section in SECTIONS and section.startswith("test-")
    ):
        raise ValueError(
            "Choose a brief, patch or test log. Chat history is unavailable."
        )
    return server.relay_context(run_id, section, offset)


def register(tool, title, *, external, destructive=False, read_only=False):
    relay.add_tool(
        tool,
        title=title,
        annotations=ToolAnnotations(
            title=title,
            readOnlyHint=read_only,
            destructiveHint=destructive,
            openWorldHint=external,
        ),
    )


register(server.discuss, "Discuss a plan with coding agents", external=True)
register(server.reply, "Reply to a proposal", external=True)
register(server.delegate, "Request a text review", external=True)
register(
    server.worktree,
    "Run a task and tests in a worktree",
    external=True,
    destructive=True,
)
register(server.open_worker, "Show a finished worker", external=True)
register(handover, "Hand over a task", external=True)
register(prepare_handover, "Draft a local handover", external=False)
register(
    relay_context, "Read brief or worktree evidence", external=False, read_only=True
)
register(server.check, "Check job progress", external=False)
register(server.cancel, "Cancel an active job", external=False, destructive=True)


if __name__ == "__main__" and os.getenv("AGENT_RELAY_CHILD") != "1":
    relay.run()
