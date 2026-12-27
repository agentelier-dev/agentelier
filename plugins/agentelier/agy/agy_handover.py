# ABOUTME: Supplies the current Antigravity conversation UUID for a requested handover.
# ABOUTME: Preserves explicit session choices and leaves unrelated tool calls unchanged.

import json
import sys
from uuid import UUID


def handover_input(event):
    if event.get("hookEventName") != "PreToolUse":
        return {}
    tool = event.get("toolCall", {})
    args = tool.get("args", {})
    lazy = tool.get("name") == "call_mcp_tool"
    if lazy:
        if (
            args.get("ServerName") != "agentelier_relay"
            or args.get("ToolName") != "handover"
        ):
            return {}
        args = args.get("Arguments", {})
    elif tool.get("name") != "mcp_agentelier_relay_handover":
        return {}
    if args.get("source") != "agy" or args.get("source_session") not in (None, ""):
        return {}
    session_id = event.get("conversationId")
    if not isinstance(session_id, str) or str(UUID(session_id)) != session_id.lower():
        return {}
    change = {"source_session": session_id}
    if lazy:
        change = {"Arguments": {**args, **change}}
    return {"overwrite": change}


if __name__ == "__main__":
    try:
        result = handover_input(json.load(sys.stdin))
    except (AttributeError, ValueError, TypeError):
        result = {}
    # Explicit pass-through keeps normal permission checks on older CLI builds.
    print(json.dumps({"decision": "allow", **result}))
