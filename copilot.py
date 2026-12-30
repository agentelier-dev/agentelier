"""Use GitHub Copilot's native JSONL protocol and checkout-scoped file tools."""

import glob
import json
import os
from pathlib import Path
from uuid import UUID, uuid4

from launchers import local_environment


def environment() -> dict:
    """Use native sign-in without inheriting shell credentials or provider overrides."""
    settings = local_environment()
    if path := os.getenv("COPILOT_HOME"):
        settings["COPILOT_HOME"] = path
    if path := os.getenv("GH_CONFIG_DIR"):
        settings["GH_CONFIG_DIR"] = path
    return {
        **settings,
        "AGENT_RELAY_CHILD": "1",
        "COPILOT_ALLOW_ALL": "false",
        "COPILOT_ASSISTED_APPROVAL": "false",
        "COPILOT_PLUGIN_DIR_ONLY": "true",
        "COPILOT_DISABLE_LOGIN_SHELL_ENV": "true",
    }


def command(tree: Path | None = None, title: str | None = None) -> list[str]:
    args = [
        "copilot",
        "--disable-builtin-mcps",
        "--disable-client-telemetry",
        "--no-ask-user",
        "--no-custom-instructions",
        "--disallow-temp-dir",
        "--sync-session=off",
        "--output-format",
        "json",
        "--stream",
        "off",
        "--session-id",
        str(uuid4()),
        "--name",
        title or "Relay · Copilot",
        "--deny-tool=shell",
        "--deny-tool=url",
    ]
    if tree is None:
        return [*args, "--available-tools=", "--deny-tool=read", "--deny-tool=write"]
    # Copilot's shell rules match subcommands, not complete argv. Relay runs
    # the exact test arrays separately after the worker finishes.
    root = glob.escape(tree.resolve().as_posix())
    return [
        *args,
        "--available-tools",
        "view",
        "glob",
        "grep",
        "edit",
        "create",
        "apply_patch",
        f"--allow-tool=write({root}/**)",
    ]


def final_answer(data: dict) -> str | None:
    if (
        isinstance(data, dict)
        and data.get("phase") == "final_answer"
        and not data.get("toolRequests")
    ):
        text = data.get("content")
        if isinstance(text, str) and text.strip():
            return text
    return None


def result(stdout: bytes) -> tuple[str, str]:
    """Only take the visible final answer from a single successful session."""
    session = answer = None
    finished = False
    for line in stdout.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        kind = event["type"]
        if finished or kind in ("session.error", "session.abort", "error"):
            raise ValueError("Invalid Copilot turn.")
        if kind == "session.start":
            if session:
                raise ValueError("Multiple Copilot sessions.")
            session = str(UUID(str(event["data"]["sessionId"])))
        elif (
            kind == "assistant.message"
            and session
            and not (
                event.get("agentId")
                or event.get("checkpoint")
                or event.get("ephemeral")
            )
        ):
            answer = final_answer(event["data"])
        elif kind == "result":
            if (
                type(event["exitCode"]) is not int
                or event["exitCode"] != 0
                or event["sessionId"] != session
            ):
                raise ValueError("Unsuccessful Copilot result.")
            finished = True
    if not finished or not session or not answer:
        raise ValueError("Incomplete Copilot turn.")
    return session, answer
