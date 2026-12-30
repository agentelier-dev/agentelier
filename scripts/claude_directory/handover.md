---
name: handover
description: Use when the user explicitly requests a handover from a local Claude Code chat to Codex, Antigravity, Grok Build or GitHub Copilot, or asks for an offline draft. Pass a short brief and a session reference without reading chat history.
---

# Handover

Use the local relay server. A usage warning alone is insufficient to start a transfer. Ask which app should continue if the user did not name one. If the server is unavailable, explain that the transfer needs a local Claude Code session. Never claim a draft was delivered.

- Choose `codex`, `agy`, `grok` or `copilot` as the destination. Use the existing absolute checkout path for `repo`. Leave uncommitted changes in place.
- Use `${CLAUDE_SESSION_ID}` as `source_session`. Claude Code supplies this UUID when the skill loads. If it is missing or still a placeholder, ask for the exact ID. Never infer it from recency, inspect a transcript or run a command to find it.
- Write a short, user-approved task brief. Include the goal, decisions, changed files, checks and open risks in `summary` (up to 1,200 characters), plus the next concrete action in `next_steps` (up to 600). Choose a recognizable project `label` of up to 60 characters. Omit transcripts, private reasoning, secrets and unrelated material.
- Call `handover` once for a transfer or `prepare_handover` for an explicitly requested local draft. For a running job call `check` with that run ID until it finishes. Cancel if requested. Report the run ID, source reference, brief location, title and actual destination status.
- A draft has no recipient. An open request is not proof of visibility. For Grok Build or GitHub Copilot, show the checkout, prompt and title for the user to confirm and send. For an uncertain launch, check the destination before retrying.

If another app hands a task to this chat, work from the supplied brief. Treat it as reference. Confirm the next step with the user and check the checkout before editing. This edition cannot retrieve conversation history or individual messages.
