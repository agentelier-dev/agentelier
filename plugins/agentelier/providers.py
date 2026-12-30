# ABOUTME: Runs one isolated, schema-constrained CLI turn for a discussion peer.
# ABOUTME: Reads only the final provider result and keeps raw diagnostics out of relay errors.

import asyncio
import json
import os
from pathlib import Path
from process_env import agent_environment
from runtime import spawn, stop_group
from tempfile import TemporaryDirectory

import copilot

TIMEOUT_SECONDS = 150


class ProviderError(Exception):
    """A provider could not deliver a complete structured turn."""


def grok_command(commands: list[str] | None = None) -> list[str]:
    """Keep discussions and briefs tool-free. Workers may edit the checkout."""
    args = [
        "grok",
        "--no-memory",
        "--no-subagents",
        "--disable-web-search",
        "--verbatim",
        "--sandbox",
        "strict",
        "--permission-mode",
        "default",
        "--output-format",
        "json",
    ]
    if commands is None:
        # Grok treats an empty --tools argument as the default toolset.
        return [*args, "--deny", "*"]
    tools = "read_file,list_dir,grep,write,search_replace,edit,apply_patch"
    if commands:
        tools += ",run_terminal_cmd,bash"
    args.extend(["--tools", tools, "--deny", "MCPTool", "--allow", "Edit(./**)"])
    for cmd in commands:
        # Literal Bash rules also match longer commands by prefix. A single
        # character class makes this a whole-command glob instead.
        args.extend(["--allow", f"Bash([{cmd[0]}]{cmd[1:]})"])
    return args


def grok_result(stdout: bytes) -> dict:
    """Grok emits one pretty-printed JSON document, including on schema failure."""
    result = json.loads(stdout)
    if (
        result["stopReason"] != "end_turn"
        or result.get("is_error")
        or result.get("structuredOutputError")
    ):
        raise ProviderError("grok returned an incomplete turn")
    return result


def _request(agent: str, prompt: str, schema: dict, directory: str):
    spec = json.dumps(schema)
    if agent == "copilot":
        return copilot.command(), (
            f"Respond with one JSON object matching this schema. No markdown or extra text.\n{spec}\n{prompt}"
        )
    if agent == "grok":
        return [*grok_command(), "--json-schema", spec, "-p"], prompt
    if agent == "codex":
        path = Path(directory, "schema.json")
        path.write_text(spec, encoding="utf-8")
        return [
            "codex",
            "--no-daemon",
            "exec",
            "--no-subagents",
            "--ignore-user-config",
            "--ephemeral",
            "--skip-git-repo-check",
            "--sandbox",
            "read-only",
            "--disable",
            "shell_tool",
            "--disable",
            "apps",
            "--disable",
            "plugins",
            "--config",
            'web_search="disabled"',
            "--output-schema",
            str(path),
            "--json",
            "-",
        ], prompt
    if agent == "claude":
        return [
            "claude",
            "-p",
            "--restricted",
            "--strict-mcp-config",
            "--tools",
            "",
            "--disable-slash-commands",
            "--no-session-persistence",
            "--output-format",
            "json",
            "--json-schema",
            spec,
        ], prompt
    if agent == "agy":
        deny = [
            "command(*)",
            "mcp(*)",
            "write_file(*)",
            "read_file(*)",
            "read_url(*)",
            "execute_url(*)",
        ]
        message = {"event": "user", "message": {"content": prompt}}
        return [
            "agy",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--disable-slash-commands",
            "--sandbox",
            "--print-timeout",
            f"{TIMEOUT_SECONDS}s",
            "--settings",
            json.dumps({"permissions": {"deny": deny}}),
            "--json-schema",
            spec,
        ], json.dumps(message) + "\n"
    raise ProviderError("Unknown provider")


def _result(agent: str, stdout: bytes) -> dict:
    if agent == "copilot":
        _, answer = copilot.result(stdout)
        return json.loads(answer)
    if agent == "grok":
        return grok_result(stdout)["structuredOutput"]
    if agent == "claude":
        events = json.loads(stdout)
        final = events[-1] if isinstance(events, list) else events
        if (
            final["type"] != "result"
            or final["subtype"] != "success"
            or final["is_error"] is not False
        ):
            raise ProviderError("claude reported an unsuccessful turn")
        return final["structured_output"]

    events = [json.loads(line) for line in stdout.splitlines() if line.strip()]
    final = events[-1]
    if agent == "agy":
        if final["event"] != "result":
            raise ProviderError("agy returned an incomplete turn")
        result = final["result"]
        if result["status"] != "SUCCESS" or result.get("finished_reason"):
            raise ProviderError("agy reported an unsuccessful turn")
        return result["structured_output"]

    if final["type"] != "turn.completed":
        raise ProviderError("codex returned an incomplete turn")
    for event in reversed(events):
        if (
            event["type"] == "item.completed"
            and event["item"]["type"] == "agent_message"
            and event["item"].get("phase") == "final_answer"
        ):
            return json.loads(event["item"]["text"])
    raise ProviderError("codex returned no final message")


def provider_environment(agent: str) -> dict:
    return copilot.environment() if agent == "copilot" else agent_environment()


async def ask(agent: str, prompt: str, schema: dict) -> dict:
    """Use a fresh working directory and send the full prompt through stdin."""
    if os.environ.get("AGENT_RELAY_CHILD"):
        raise ProviderError("Nested relay calls are disabled")
    try:
        with TemporaryDirectory(prefix="agentelier-") as directory:
            args, data = _request(agent, prompt, schema, directory)
            process = await spawn(
                *args,
                cwd=directory,
                env=provider_environment(agent),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            # Keep draining both pipes during teardown, even if a tool inherited them.
            streams = asyncio.create_task(process.communicate(data.encode()))
            try:
                stdout, _ = await asyncio.wait_for(
                    asyncio.shield(streams), TIMEOUT_SECONDS
                )
            except (TimeoutError, asyncio.CancelledError):
                stop_group(process)
                await streams
                raise
    except TimeoutError:
        raise ProviderError(f"{agent} timed out after {TIMEOUT_SECONDS}s") from None
    except OSError:
        raise ProviderError(
            f"Could not run {agent}. Check CLI installation and PATH."
        ) from None
    if process.returncode:
        raise ProviderError(
            f"{agent} exited with code {process.returncode}. Check CLI sign-in and quota."
        )
    try:
        output = _result(agent, stdout)
    except (ValueError, KeyError, IndexError, TypeError, RecursionError):
        raise ProviderError(f"{agent} returned an invalid response") from None
    if not isinstance(output, dict):
        raise ProviderError(f"{agent} returned a non-object response")
    return output
