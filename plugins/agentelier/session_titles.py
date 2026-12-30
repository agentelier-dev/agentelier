# ABOUTME: Names untitled sessions and groups visible Codex work through provider APIs.
# ABOUTME: Verifies the exact checkout and reads back each change before reporting success.

import asyncio
from contextlib import ExitStack
from pathlib import Path
from uuid import UUID

from agy_desktop import state_root
from runtime import launch_lock
from codex_server import codex_server


def _identity(session_id, cwd):
    session = str(UUID(session_id))
    if session != session_id.lower() or not Path(cwd).is_absolute():
        raise ValueError("Expected a session UUID and an absolute checkout path.")
    return session, Path(cwd).resolve(strict=True)


def _check_session(session, cwd, actual_id, actual_cwd):
    # Claude's directory lookup can fall back to another worktree of the same repo.
    if session != actual_id or not actual_cwd or Path(actual_cwd).resolve() != cwd:
        raise ValueError("Session does not belong to this checkout.")


def _verified(title, stored):
    if stored == title:
        return {"status": "named", "title": title}
    return {"status": "unavailable"}


async def _thread(request, session, cwd):
    thread = (await request("thread/read", threadId=session))["thread"]
    _check_session(session, cwd, thread["id"], thread["cwd"])
    return thread


async def _codex(session, cwd, title):
    async with codex_server() as request:
        if existing := (await _thread(request, session, cwd)).get("name"):
            return {"status": "unchanged", "title": existing}
        await request("thread/name/set", threadId=session, name=title)
        return _verified(title, (await _thread(request, session, cwd)).get("name"))


def _claude(session, cwd, title):
    from claude_agent_sdk import get_session_info, rename_session

    def read():
        info = get_session_info(session, directory=str(cwd))
        if info is None:
            raise ValueError("Claude session unavailable.")
        _check_session(session, cwd, info.session_id, info.cwd)
        return info.custom_title

    if existing := read():
        return {"status": "unchanged", "title": existing}
    rename_session(session, title, directory=str(cwd))
    return _verified(title, read())


async def set_title(agent: str, session_id: str, cwd: Path, title: str) -> dict:
    """Best-effort naming. Never replace an existing title or fail a completed job."""
    try:
        session, cwd = _identity(session_id, cwd)
        title = title.strip()
        if not title:
            return {"status": "unavailable"}
        if agent == "codex":
            async with asyncio.timeout(20):
                return await _codex(session, cwd, title)
        if agent == "claude":
            return await asyncio.to_thread(_claude, session, cwd, title)
    except (ImportError, OSError, TypeError, KeyError, ValueError, AttributeError):
        pass
    return {"status": "unavailable"}


async def _relay_section(request):
    # Independent Relay workers must not both create a section on first use.
    with ExitStack() as stack:
        root = state_root()
        while True:
            try:
                stack.enter_context(launch_lock(root, 0))
                break
            except TimeoutError:
                await asyncio.sleep(0.05)

        cursor = None
        seen = set()
        while cursor not in seen:
            seen.add(cursor)
            page = await request("threadSection/list", cursor=cursor, limit=100)
            for section in page["data"]:
                if section["name"] == "Relay":
                    return section["id"]
            cursor = page["nextCursor"]
            if not cursor:
                created = await request("threadSection/create", name="Relay")
                return created["section"]["id"]
        raise ValueError("Repeated Codex section page.")


def _placement(status, section):
    return {"status": status, "section": section["name"], "section_id": section["id"]}


async def show_codex(session_id: str, cwd: Path) -> dict:
    """Append a requested desktop thread to Relay unless it already has a section."""
    try:
        session, cwd = _identity(session_id, cwd)
        async with asyncio.timeout(20), codex_server() as request:
            section = (await _thread(request, session, cwd)).get("section")
            if section is not None:
                return _placement("unchanged", section)
            section_id = await _relay_section(request)
            # The user may have organized this thread while Relay waited.
            section = (await _thread(request, session, cwd)).get("section")
            if section is not None:
                return _placement("unchanged", section)
            if not section_id:
                return {"status": "unavailable"}
            await request("thread/section/move", threadId=session, sectionId=section_id)
            section = (await _thread(request, session, cwd))["section"]
            if section and section["id"] == section_id:
                return _placement("grouped", section)
    except (OSError, TypeError, KeyError, ValueError, AttributeError):
        pass
    return {"status": "unavailable"}
