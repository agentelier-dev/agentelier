# ABOUTME: Runs persistent provider sessions in a delegated worktree or seeds a handover.
# ABOUTME: Saves private process logs and returns the native ID and final visible reply.

import asyncio
import json
import os
import re
from pathlib import Path
from process_env import agent_environment
from runtime import spawn, stop_group
from uuid import UUID

import copilot
from providers import ProviderError, grok_command, grok_result

WORK_SECONDS = 1200
HANDOVER_SECONDS = 150
GROK_REPORT = {
    "type": "object",
    "properties": {
        "report": {
            "type": "string",
            "description": "Final user-visible answer with changes, test results and outstanding issues.",
        }
    },
    "required": ["report"],
    "additionalProperties": False,
}


def _launch(agent, prompt, tests, handover, timeout, *, repo=None, title=None):
    if agent == "copilot":
        return copilot.command(None if handover else repo, title), prompt
    if agent == "codex":
        command = [
            "codex",
            "--no-daemon",
            "exec",
            "--no-subagents",
            "--ignore-user-config",
            "--skip-git-repo-check",
            "--disable",
            "apps",
            "--disable",
            "plugins",
            "--config",
            'web_search="disabled"',
            "--sandbox",
            "read-only" if handover else "workspace-write",
        ]
        if handover:
            command.extend(["--disable", "shell_tool"])
        return [*command, "--json", "-"], prompt

    # Native providers normalize shell commands. Only pass simple literal test arguments.
    commands = [
        " ".join(argv)
        for argv in tests
        if argv and all(re.fullmatch(r"[a-zA-Z0-9._:/@+-]+", arg) for arg in argv)
    ]
    if agent == "grok":
        args = grok_command(None if handover else commands)
        return [*args, "--json-schema", json.dumps(GROK_REPORT), "-p"], prompt
    if agent == "claude":
        command = [
            "claude",
            "-p",
            "--restricted",
            "--strict-mcp-config",
            "--disable-slash-commands",
            "--permission-prompts",
            "none",
            "--output-format",
            "stream-json",
            "--verbose",
            "--tools",
            "" if handover else "Read,Glob,Grep,Write,Edit,Bash",
        ]
        if not handover:
            command.extend(["--permission-mode", "acceptEdits"])
            if commands:
                command.extend(
                    ["--allowedTools", *(f"Bash({cmd})" for cmd in commands)]
                )
        return command, prompt

    if agent == "agy":
        deny = ["mcp(*)", "read_url(*)", "execute_url(*)", "download_url(*)"]
        permissions = {"deny": deny}
        command = [
            "agy",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--disable-slash-commands",
            "--sandbox",
            "--print-timeout",
            f"{timeout}s",
        ]
        if handover:
            deny.extend(["command(*)", "read_file(*)", "write_file(*)"])
        else:
            command.extend(["--mode", "accept-edits"])
            permissions["allow"] = [
                "command(regex:^" + " ".join(map(re.escape, cmd.split())) + "$)"
                for cmd in [
                    *commands,
                    "ls",
                    "ls -la",
                    "pwd",
                    "git status --short",
                    "git diff",
                ]
            ]
        command.extend(["--settings", json.dumps({"permissions": permissions})])
        return command, json.dumps(
            {"event": "user", "message": {"content": prompt}}
        ) + "\n"

    raise ProviderError("Unknown provider")


def _result(agent, log):
    session = answer = final = None
    with log.open("rb") as stream:
        for line in stream:
            if not line.strip():
                continue
            final = json.loads(line)
            if agent == "codex":
                if final["type"] == "thread.started":
                    session = final["thread_id"]
                elif final["type"] == "item.completed":
                    item = final["item"]
                    if (
                        item["type"] == "agent_message"
                        and item.get("phase") == "final_answer"
                    ):
                        answer = item["text"]

    if final and agent == "claude" and final["type"] == "result":
        if final["subtype"] == "success" and final["is_error"] is False:
            session, answer = final["session_id"], final["result"]
    elif final and agent == "agy" and final["event"] == "result":
        result = final["result"]
        if result["status"] == "SUCCESS" and not result.get("finished_reason"):
            session, answer = result["conversation_id"], result["response"]
    elif agent == "codex" and (not final or final["type"] != "turn.completed"):
        raise ProviderError("codex returned an incomplete turn")

    if (
        not isinstance(session, str)
        or not isinstance(answer, str)
        or not answer.strip()
    ):
        raise ProviderError(f"{agent} returned no completed session and reply")
    return str(UUID(session)), answer


def _log(path):
    return os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb")


async def run_agent(
    agent: str,
    repo: Path,
    prompt: str,
    log_dir: Path,
    tests: list[list[str]],
    *,
    handover: bool = False,
    title: str | None = None,
) -> tuple[str, str]:
    """Run a single turn with native session persistence, without shell interpolation."""
    if os.environ.get("AGENT_RELAY_CHILD"):
        raise ProviderError("Nested relay calls are disabled")
    timeout = HANDOVER_SECONDS if handover else WORK_SECONDS
    command, data = _launch(
        agent, prompt, tests, handover, timeout, repo=repo, title=title
    )
    path = log_dir / "worker.jsonl"
    try:
        log_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        with _log(path) as output, _log(log_dir / "worker.stderr.log") as errors:
            env = agent_environment()
            child = await spawn(
                *command,
                cwd=repo,
                env=copilot.environment(env) if agent == "copilot" else env,
                stdin=asyncio.subprocess.PIPE,
                # Both raw streams can include private reasoning.
                stdout=asyncio.subprocess.PIPE
                if agent in ("grok", "copilot")
                else output,
                stderr=errors,
            )
            try:
                stdout, _ = await asyncio.wait_for(
                    child.communicate(data.encode()), timeout
                )
            finally:
                stop_group(child)
                await child.wait()
            if agent in ("grok", "copilot") and child.returncode == 0:
                if agent == "copilot":
                    session, report = copilot.result(stdout)
                else:
                    result = grok_result(stdout)
                    report = result["structuredOutput"]["report"]
                    if not isinstance(report, str) or not report.strip():
                        raise ProviderError("grok returned no final report")
                    if not isinstance(result["sessionId"], str):
                        raise ProviderError("grok returned no session ID")
                    session = str(UUID(result["sessionId"]))
                record = {"sessionId": session, "report": report}
                output.write((json.dumps(record, ensure_ascii=False) + "\n").encode())
                return session, report
        if child.returncode:
            raise ProviderError(
                f"{agent} exited with code {child.returncode}. Check its private logs."
            )
        return _result(agent, path)
    except TimeoutError:
        raise ProviderError(f"{agent} timed out after {timeout}s") from None
    except OSError:
        raise ProviderError(
            f"Could not run {agent}. Check CLI, worktree and log paths."
        ) from None
    except (ValueError, KeyError, TypeError, RecursionError):
        raise ProviderError(f"{agent} returned an invalid response") from None
