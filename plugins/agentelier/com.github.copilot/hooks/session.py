"""Supply the active Copilot session to Relay without making a permission decision."""

import json
import sys
from uuid import UUID


def handover_input(event):
    if event.get("toolName") not in (
        "relay-handover",
        "relay-prepare_handover",
    ) or event.get("agentId"):
        return {}
    args = event["toolArgs"]
    if isinstance(args, str):
        args = json.loads(args)
    if args.get("source") != "copilot" or args.get("source_session"):
        return {}
    return {"modifiedArgs": {**args, "source_session": str(UUID(event["sessionId"]))}}


if __name__ == "__main__":
    try:
        result = handover_input(json.load(sys.stdin))
    except (ValueError, KeyError, TypeError, AttributeError):
        result = {}
    print(json.dumps(result))
