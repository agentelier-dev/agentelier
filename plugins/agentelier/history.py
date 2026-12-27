# ABOUTME: Reads one named local conversation for an Agentelier handover.
# ABOUTME: Exports only visible messages and excludes tool records and private reasoning.

import asyncio
import json
from pathlib import Path
from uuid import UUID

from codex_server import codex_server


def _append(messages: list[dict], role: str, content, phase=None):
    if isinstance(content, list):
        content = "\n".join(
            block["text"] for block in content if block.get("type") == "text"
        )
    if isinstance(content, str) and content.strip():
        message = {"role": role, "text": content}
        if phase == "commentary":
            message["phase"] = phase
        messages.append(message)


def _claude(session: str, repo: Path):
    from claude_agent_sdk import get_session_messages

    messages = []
    for event in get_session_messages(session, directory=str(repo)):
        if event.type in ("user", "assistant"):
            _append(messages, event.type, event.message["content"])
    return messages


def _agy(session: str):
    roles = {
        ("USER_INPUT", "USER_EXPLICIT"): "user",
        ("PLANNER_RESPONSE", "MODEL"): "assistant",
    }
    logs = [
        (Path.home() / ".gemini" / client / "brain").resolve()
        / session
        / ".system_generated/logs"
        for client in ("antigravity-cli", "antigravity")
    ]
    # Prefer the full record in either client. A short transcript can omit message text.
    filenames = ("transcript_full.jsonl", "transcript.jsonl")
    for path in (folder / name for name in filenames for folder in logs):
        if not path.is_file() or path.resolve() != path:
            continue
        messages = []
        with path.open(encoding="utf-8") as transcript:
            for line in transcript:
                if not line.strip():
                    continue
                event = json.loads(line)
                role = roles.get((event.get("type"), event.get("source")))
                if role is None:
                    continue
                if "content" in (event.get("truncated_fields") or []):
                    raise ValueError(
                        "AGY marked visible message content as truncated. A full transcript is required."
                    )
                text = event.get("content")
                if not isinstance(text, str):
                    continue
                # AGY wraps explicit input with metadata and settings outside this element.
                if role == "user" and text.startswith("<USER_REQUEST>"):
                    body, end, _ = text.removeprefix("<USER_REQUEST>").rpartition(
                        "</USER_REQUEST>"
                    )
                    if not end:
                        raise ValueError("Incomplete AGY user request.")
                    text = body.removeprefix("\n").removesuffix("\n")
                _append(messages, role, text)
        return messages
    return []


def _visible_answer(item):
    if item.get("phase") not in (None, "commentary", "partial_answer", "final_answer"):
        return False
    moderation = item.get("moderation") or {}
    display = moderation.get("display")
    if display is not None:
        return display.get("mode") == "show"
    return not moderation.get("moderated")


async def _codex(session: str, repo: Path):
    async with codex_server() as request:
        thread = (await request("thread/read", threadId=session))["thread"]
        cwd = Path(thread["cwd"]).resolve()
        if thread["id"] != session or not cwd.is_relative_to(repo):
            raise ValueError("The Codex thread does not belong to this workspace.")
        messages = []
        cursor = None
        seen = set()
        while True:
            page = await request(
                "thread/turns/list",
                threadId=session,
                itemsView="full",
                sortDirection="asc",
                limit=20,
                cursor=cursor,
            )
            for turn in page["data"]:
                for item in turn["items"]:
                    if item["type"] == "userMessage":
                        _append(messages, "user", item["content"])
                    elif item["type"] == "agentMessage" and _visible_answer(item):
                        _append(messages, "assistant", item["text"], item.get("phase"))
            cursor = page["nextCursor"]
            if not cursor:
                return messages
            if cursor in seen:
                raise ValueError("Codex repeated a history page.")
            seen.add(cursor)


async def export_history(agent: str, session_id: str, repo: Path) -> list[dict]:
    """Return visible text in order, tagging Codex commentary for optional omission."""
    try:
        session = str(UUID(session_id))
        if session != session_id.lower():
            raise ValueError
    except (ValueError, AttributeError, TypeError):
        raise ValueError("Expected a session UUID.") from None
    repo = repo.resolve(strict=True)
    try:
        async with asyncio.timeout(30):
            if agent == "codex":
                messages = await _codex(session, repo)
            elif agent == "claude":
                messages = await asyncio.to_thread(_claude, session, repo)
            elif agent == "agy":
                messages = await asyncio.to_thread(_agy, session)
            else:
                raise ValueError("Unknown source provider.")
    except (
        ImportError,
        OSError,
        TypeError,
        KeyError,
        AttributeError,
        json.JSONDecodeError,
    ):
        raise ValueError(f"Unable to export {agent} history.") from None
    if not messages:
        raise ValueError(f"No visible messages available for this {agent} session.")
    return messages
