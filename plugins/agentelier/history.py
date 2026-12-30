# ABOUTME: Reads one named local conversation for an Agentelier handover.
# ABOUTME: Exports only visible messages and excludes tool records and private reasoning.

import asyncio
import json
import os
import re
from itertools import groupby
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

from codex_server import codex_server
from copilot import final_answer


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


def _grok_updates(session: str, repo: Path):
    home = Path(os.environ.get("GROK_HOME") or Path.home() / ".grok").resolve()
    sessions = home / "sessions"
    encoded = quote(str(repo), safe="")
    if len(encoded) <= 255:
        path = sessions / encoded / session / "updates.jsonl"
        if path.is_file() and path.resolve() == path:
            return path
    else:
        # Grok stores a .cwd marker when the encoded path would exceed NAME_MAX.
        for path in sessions.glob(f"*/{session}/updates.jsonl"):
            marker = path.parent.parent / ".cwd"
            if (
                path.is_file()
                and path.resolve() == path
                and marker.is_file()
                and marker.resolve() == marker
                and marker.read_text(encoding="utf-8").rstrip("\n") == str(repo)
            ):
                return path
    return None


def _grok_replay(session: str, repo: Path, path: Path):
    # Read the ACP replay stream. Model-facing messages include private context.
    summary = path.with_name("summary.json")
    if summary.is_symlink():
        raise ValueError("Invalid Grok session summary.")
    if summary.is_file():
        record = json.loads(summary.read_text(encoding="utf-8"))
        info = record["info"]
        if info["id"] != session or Path(info["cwd"]).resolve() != repo:
            raise ValueError("Grok session does not belong to this workspace.")
        if record.get("hidden") or (record.get("session_kind") or "").startswith(
            "subagent"
        ):
            raise ValueError("Choose a visible Grok Build session.")
    with path.open(encoding="utf-8") as transcript:
        for line in transcript:
            if not line.strip():
                continue
            event = json.loads(line)
            method = event.get("method")
            if method not in ("session/update", "_x.ai/session/update"):
                continue
            params = event["params"]
            if params["sessionId"] != session:
                raise ValueError("Grok replay belongs to a different session.")
            update = params["update"]
            if (
                method == "session/update"
                or update.get("sessionUpdate") == "rewind_marker"
            ):
                yield update


def _grok_group(update):
    meta = update.get("_meta") or {}
    kind = None if meta.get("hostTurn") else update.get("sessionUpdate")
    return kind, meta.get("promptIndex")


def _grok_tui(session: str, repo: Path, path: Path):
    roles = {"user_message_chunk": "user", "agent_message_chunk": "assistant"}
    messages = []
    starts = []
    has_index = False
    for (kind, index), chunks in groupby(
        _grok_replay(session, repo, path), _grok_group
    ):
        if kind == "rewind_marker":
            for marker in chunks:
                target = marker["target_prompt_index"]
                if type(target) is not int or not 0 <= target <= len(starts):
                    raise ValueError("Invalid Grok rewind marker.")
                if target < len(starts):
                    del messages[starts[target] :]
                    del starts[target:]
            continue
        role = roles.get(kind)
        if not role:
            continue
        # Hidden user prompts count towards rewind positions. Unindexed interjections do not.
        if role == "user":
            if index is not None or not has_index:
                starts.append(len(messages))
            has_index |= index is not None
        text = []
        for chunk in chunks:
            meta = chunk.get("_meta") or {}
            content = chunk["content"]
            block = content.get("_meta") or {}
            if (
                meta.get("hideFromScrollback")
                or content.get("type") != "text"
                or "bash_command" in block
            ):
                continue
            # A skill or interjection can expand to several model-only blocks.
            if role == "user" and (
                "displayText" in block or block.get("combinedDisplayTexts")
            ):
                for prompt in block.get("combinedDisplayTexts") or [
                    block["displayText"]
                ]:
                    if isinstance(prompt, str):
                        _append(messages, role, prompt)
                break
            if not meta.get("interjection") and not block.get("displayAsSkill"):
                text.append(content["text"])
        else:
            _append(messages, role, "".join(text))
    return messages


def _grok_transcript(session: str, repo: Path):
    home = Path(os.environ.get("CURSOR_DATA_DIR") or Path.home() / ".cursor").resolve()
    project = re.sub(r"[^a-zA-Z0-9]+", "-", str(repo)).strip("-")
    root = home / "projects" / project / "agent-transcripts"
    for folder in (root / session, root):
        path = folder / f"{session}.jsonl"
        if path.is_file() and path.resolve() == path:
            return path
    return None


def grok_is_desktop(session: str, repo: Path) -> bool:
    return _grok_transcript(str(UUID(session)), repo.resolve()) is not None


def _grok_desktop(path: Path):
    messages = []
    with path.open(encoding="utf-8") as transcript:
        for line in transcript:
            if not line.strip():
                continue
            event = json.loads(line)
            role = event.get("role")
            if role not in ("user", "assistant"):
                continue
            blocks = event["message"]["content"]
            if not isinstance(blocks, list):
                continue
            if role == "assistant":
                _append(messages, role, blocks)
                continue
            for block in blocks:
                if block.get("type") != "text":
                    continue
                # The Agents Window wraps explicit prompts in a user_query element.
                text = block["text"]
                for tag in ("timestamp", "message_address"):
                    if text.startswith(f"<{tag}>"):
                        text = text.partition(f"</{tag}>")[2].removeprefix("\n")
                if text.startswith("<user_query>") and text.endswith("</user_query>"):
                    body = text.removeprefix("<user_query>").removesuffix(
                        "</user_query>"
                    )
                    _append(messages, role, body.removeprefix("\n").removesuffix("\n"))
    return messages


def _grok(session: str, repo: Path):
    path = _grok_updates(session, repo)
    transcript = _grok_transcript(session, repo)
    if transcript:
        if path:
            raise ValueError("Both Grok Build clients have this session UUID.")
        return _grok_desktop(transcript)
    return _grok_tui(session, repo, path) if path else []


def _copilot(session: str, repo: Path):
    home = Path(os.environ.get("COPILOT_HOME") or Path.home() / ".copilot").resolve()
    path = home / "session-state" / session / "events.jsonl"
    if not path.is_file() or path.resolve() != path:
        raise ValueError(
            "No matching local Copilot CLI session. For an app session supply its ghapp://sessions/ link."
        )
    messages = []
    started = False
    with path.open(encoding="utf-8") as transcript:
        for line in transcript:
            if not line.strip():
                continue
            event = json.loads(line)
            if (
                event.get("agentId")
                or event.get("checkpoint")
                or event.get("ephemeral")
            ):
                continue
            kind = event["type"]
            data = event["data"]
            if kind == "session.start":
                if started or data["sessionId"] != session:
                    raise ValueError("Copilot history belongs to another session.")
                started = True
            if not started:
                raise ValueError("Missing Copilot session header.")
            if kind == "session.start" or (
                kind == "session.resume" and data.get("context")
            ):
                cwd = Path(data["context"]["cwd"])
                if not cwd.is_absolute() or not cwd.resolve().is_relative_to(repo):
                    raise ValueError(
                        "The Copilot session does not belong to this workspace."
                    )
            elif kind == "user.message":
                # source labels skill expansions, notifications and agent messages.
                if not (
                    data.get("source")
                    or data.get("agentAuthored")
                    or data.get("isAutopilotContinuation")
                ):
                    _append(messages, "user", data["content"])
            elif kind == "assistant.message":
                _append(messages, "assistant", final_answer(data))
    return messages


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
            elif agent == "grok":
                messages = await asyncio.to_thread(_grok, session, repo)
            elif agent == "copilot":
                messages = await asyncio.to_thread(_copilot, session, repo)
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
