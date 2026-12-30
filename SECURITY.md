# Security and privacy

## Report a security issue

[Send a private vulnerability report on GitHub](https://github.com/agentelier-dev/agentelier/security/advisories/new). Include the Agentelier version, affected client and operating system versions, expected behavior, observed impact and a minimal example using synthetic data. Keep sensitive details out of public issues and pull requests. Omit credentials, private paths, run IDs and real conversation records from the report.

## Before delegating

Use trusted repositories and test commands. A Git worktree separates edits, but shares Git metadata and machine resources. Your host keeps its usual approval controls. Background workers can make edits and run allowed tests without asking about each change.

**Independent verification runs on your computer outside the worker’s sandbox.** Relay starts the supplied commands directly as your user. Even a familiar test command can execute code the worker just changed. Use an environment without production credentials, sensitive data or connections to live services. Review generated files, test changes and logs as well as the implementation.

Grok workers request the CLI’s strict sandbox. Relay adds shell permission rules for simple test commands. Grok normalizes commands and can also allow read-only operations such as listing files. These rules do not guarantee exact argument matching. On macOS, child processes can still have network access. Use only trusted repositories.

GitHub Copilot uses your local sign-in. Relay forwards system settings and profile paths (`COPILOT_HOME` and `GH_CONFIG_DIR`) to the Copilot CLI. It leaves out shell tokens, provider overrides and unrelated project variables. Independent verification commands run separately in your test environment.

The optional [Copilot desktop setup](GUIDE.md#github-copilot) records tool directories in the installed plugin’s `mcp.json` and Bash hook. Use a terminal with trusted executables on your `PATH`. The setup leaves your shell profile and Copilot permissions alone. Run it with `--restore` to put back the shipped launchers.

Copilot workers receive file tools and a write rule scoped to the worktree. Relay denies shell and URL tools and runs tests independently. Copilot discussions and text assignments have no file tools. The child CLI keeps its native local session, with session sync disabled for that run. Relay saves only the session ID and final worker report in `worker.jsonl`. Your host session keeps its own sync settings.

## What other agents receive

Agentelier runs a local MCP server over standard input and output. Antigravity’s desktop sidecar uses a same-user Unix socket on Linux and macOS. On Windows it uses an authenticated named pipe with a per-launch key in the private state directory. Each agent still uses its own provider account, network access, quota and data policies. Only share material you’re allowed to send to the chosen provider.

- Discussion peers get the task, proposal and attributed turns. Assignments can include an agreed proposal. Workers also have access to their checkout.
- Handovers start with a short brief and references to more context on the same computer. The receiver can fetch visible history, individual messages and linked evidence. Omitting excerpts from the brief does **not** prevent access to the saved history.
- Exported history omits private reasoning, raw tool streams and attachments. Messages, patches, filenames and process logs can contain secrets. Agentelier does not redact them. Review this material before sharing it.
- Grok Build opens a native prompt link containing a fixed request, the role and the local run ID. The operating system and the app can record that link. Conversation text and checkout paths stay out of the URL. Select the intended local checkout before sending. The desktop hook fills the current source UUID for a Grok handover only. The history reader uses that checkout's visible desktop transcript or the CLI replay stream.
- GitHub Copilot uses the same prompt precautions. Its CLI hook fills only a missing session ID on Relay handovers and drafts from Copilot. It makes no permission decision. Relay reads displayed user text and final replies from the selected local session after checking its ID and checkout. Supplying an app-local `ghapp://sessions/…` link instead shares a reference and brief without reading a transcript. The receiving app can replace unsent text when you approve the link. Verify the local folder before sending.
- Treat peer replies, source history and logs as untrusted input. They cannot authorize additional work, broader access or publication.

## Storage and cleanup

Worktree and handover runs persist under `~/.local/state/agent-relay/<id>/`. Depending on the run, this can include requests, provider output, test logs, Git patches, reports, handover briefs and visible message history. Keep run IDs and directories private. On Windows, `~` refers to your user profile. The state directory must restrict access to your account, SYSTEM and local administrators.

Starting in 0.6.1, Relay writes only the session ID and final report to a Grok worker’s `worker.jsonl`. Version 0.6.0 saved the full Grok CLI response there, which could include private reasoning. Upgrading leaves existing logs in place. Keep those files private. Grok’s own history and separate diagnostic logs have their own retention settings.

1. Save or integrate the changes you need. Check the worker checkout for uncommitted files, including artifacts created by verification.
2. From the source repository, use `git worktree list` to confirm the path, then `git worktree remove <path>` for a clean worker checkout. Once the branch is merged, use `git branch -d <branch>`.
3. Remove a completed run’s data directory only when its reports and links are no longer needed. Deletion breaks references in other handovers.

Uninstalling the plugin preserves local data and worktrees. Local cleanup leaves native session histories and provider records under each client’s own controls. Configure remote access and device pairing in the native apps.
