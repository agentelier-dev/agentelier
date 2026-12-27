# ABOUTME: Supplies the current Grok Build Agents Window conversation on relay handovers.
# ABOUTME: Leaves explicit selections and the app's tool approvals unchanged.

import json
import sys
from uuid import UUID


def handover_input(event):
    args = event.get("tool_input")
    if (
        event.get("hook_event_name") != "preToolUse"
        or event.get("tool_name") != "MCP:handover"
        or event.get("mcp_server_name", "relay") != "relay"
        or not isinstance(args, dict)
        or not {"repo", "agent", "summary", "next_steps"} <= args.keys()
        or args.get("source") != "grok"
        or args.get("source_session")
    ):
        return {}
    session = str(UUID(event["conversation_id"]))
    return {"updated_input": {**args, "source_session": session}}


if __name__ == "__main__":
    try:
        result = handover_input(json.load(sys.stdin))
    except (ValueError, KeyError, TypeError, AttributeError):
        result = {}
    print(json.dumps(result))
