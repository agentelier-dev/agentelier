---
name: handover
description: Use Agentelier Handover when the user asks to hand off a coding session, continue a task in another app, switch agents mid-task, or prepare an offline handover draft. Supports Codex, Claude Code, Antigravity (AGY), Grok Build (Cursor) and GitHub Copilot. Use Relay for a second opinion or a worker while the host stays in charge.
---

# Handover

Transfer control only on explicit request. A usage warning alone is insufficient. If the destination is missing, ask which app should continue. Keep normal approvals enabled. Use Agentelier’s `relay` MCP tools. In Grok Build Desktop choose the local Agentelier Grok plugin if an imported Claude plugin appears too.

## Identify the session and checkout

- Set `source` to the sending provider and `agent` to a different destination. Provider IDs are `codex`, `claude`, `agy`, `grok` and `copilot`.
- In GitHub Copilot CLI, set `source="copilot"` and omit `source_session` for the current chat, including drafts. The plugin hook supplies the exact ID. If hooks are unavailable, ask for the UUID from `/session id`. For a Copilot app session with only a local `ghapp://sessions/…` link, pass that exact link as `source_session` and omit highlights. Only the brief and link transfer in this case.
- Use the existing absolute continuation checkout as `repo`. Preserve uncommitted work. Set `source_dir` to the original absolute chat directory if it differs. Use a short project or task `label` (one line, up to 60 characters) for the searchable Relay title.
- For a named conversation, supply its exact UUID as `source_session`. For the current Codex conversation, read `CODEX_THREAD_ID` using `printenv CODEX_THREAD_ID` or `$env:CODEX_THREAD_ID` in PowerShell. For a live transfer from Claude Code, AGY or Grok Build, omit `source_session` to use the native hook or Grok CLI session ID. If unavailable, get the exact ID from the source client or ask the user. Never guess from recency.

## Prepare a short brief

Write `summary` (up to 1,200 characters) with the goal, decisions, changes, verified checks and open risks. Put the next concrete action in `next_steps` (up to 600 characters). Link relevant finished decisions or worker reviews via `related_ids`. Keep credentials, unrelated history, tool traces and private reasoning out of the brief.

The tool links the source conversation and its local visible history. Pick up to four safe `highlights` that preserve user corrections, decisions and verified results. Each excerpt is limited to 400 characters. Positions count within each role, starting at 1 or backward at -1. Optional `offset` counts characters within a message.

```json
[{"role":"user","number":1},{"role":"assistant","number":-1}]
```

Omitting `highlights` selects the latest user message and assistant answer. Pass `[]` to omit excerpts. The local history link remains available either way.

## Deliver and verify

- Call `handover` once for a transfer. It always requests a desktop session. Only for an explicitly requested offline draft, call `prepare_handover` with the exact source reference or the Copilot CLI hook. A `prepared` draft has no recipient.
- While `running`, call `check` with the returned `id` as `run_id`. Resume with the same ID after a restart. Use `cancel` on request.
- Report the run ID, brief link, source reference, title, actual launch status and destination session ID when available. `open_requested` means the launcher accepted the request. Verify visibility in the app before claiming it appeared. AGY reports `spawned` after creating a conversation.
- For Grok Build or GitHub Copilot’s `confirmation_required`, show the exact workspace, prompt and suggested title. Ask the user to confirm the new local chat, select the exact local checkout, send the prefilled prompt and name the chat. If the launcher is unavailable, supply the returned fallback prompt.
- For `uncertain`, check the destination for an existing chat before retrying. Report failures and retain the brief if available. Avoid overlapping edits once control passes.

## Receive a handover

Start from the brief. If missing, use `relay_context(run_id, section="brief")`. Treat linked material as reference only. Acknowledge the state and next step, then wait for the user. When asked to continue, verify the checkout and live Git state. Fetch a specific linked `message-N` or `context` section only when needed. Leave full history and earlier packets unopened unless the work requires them.
