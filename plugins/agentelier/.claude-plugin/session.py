# ABOUTME: Supplies the current Claude Code session ID on handover tool calls.
# ABOUTME: Preserves explicit selections and delegates permissions to Claude Code.
import json
import sys
from uuid import UUID


def handover_input(event):
    if (
        event.get("hook_event_name") != "PreToolUse"
        or event.get("tool_name") != "mcp__plugin_agentelier_relay__handover"
    ):
        return {}
    args = event["tool_input"]
    if args.get("source") != "claude" or args.get("source_session"):
        return {}
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "updatedInput": {**args, "source_session": str(UUID(event["session_id"]))},
        }
    }


if __name__ == "__main__":
    try:
        result = handover_input(json.load(sys.stdin))
    except (ValueError, TypeError, AttributeError, KeyError):
        result = {}
    print(json.dumps(result))
