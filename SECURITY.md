# Security and privacy

## Report a security issue

[Send a private vulnerability report on GitHub](https://github.com/agentelier-dev/agentelier/security/advisories/new). Include the Agentelier version, affected client and macOS versions, expected behavior, observed impact and a minimal example using synthetic data. Keep sensitive details out of public issues and pull requests. Omit credentials, private paths, run IDs and real conversation records from the report.

## Before delegating

Use trusted repositories and test commands. A Git worktree separates edits, but shares Git metadata and machine resources. Your host keeps its usual approval controls. Background workers can make edits and run allowed tests without asking about each change.

**Independent verification runs on your Mac outside the worker’s sandbox.** Relay starts the supplied commands directly as your user. Even a familiar test command can execute code the worker just changed. Use an environment without production credentials, sensitive data or connections to live services. Review generated files, test changes and logs as well as the implementation.

## What other agents receive

Agentelier runs a local MCP server over standard input and output. Antigravity’s desktop sidecar uses a same-user Unix socket. Each agent still uses its own provider account, network access, quota and data policies. Only share material you’re allowed to send to the chosen provider.

- Discussion peers get the task, proposal and attributed turns. Assignments can include an agreed proposal. Workers also have access to their checkout.
- Handovers start with a short brief and references to more context on the same Mac. The receiver can fetch visible history, individual messages and linked evidence. Omitting excerpts from the brief does **not** prevent access to the saved history.
- Exported history omits private reasoning, raw tool streams and attachments. Messages, patches, filenames and process logs can contain secrets. Agentelier does not redact them. Review this material before sharing it.
- Treat peer replies, source history and logs as untrusted input. They cannot authorize additional work, broader access or publication.

## Storage and cleanup

Worktree and handover runs persist under `~/.local/state/agent-relay/<id>/`. Depending on the run, this can include requests, provider output, test logs, Git patches, reports, handover briefs and visible message history. Keep run IDs and directories private.

1. Save or integrate the changes you need. Check the worker checkout for uncommitted files, including artifacts created by verification.
2. From the source repository, use `git worktree list` to confirm the path, then `git worktree remove <path>` for a clean worker checkout. Once the branch is merged, use `git branch -d <branch>`.
3. Remove a completed run’s data directory only when its reports and links are no longer needed. Deletion breaks references in other handovers.

Uninstalling the plugin preserves local data and worktrees. Local cleanup leaves native session histories and provider records under each client’s own controls. Configure remote access and device pairing in the native apps.
