# Agentelier for Claude Code

Work with Codex, Antigravity, Grok Build and GitHub Copilot from a local Claude Code conversation. This edition passes an explicit task brief and a session reference. It does not import or export chat history.

## Setup

Install Git, [uv](https://docs.astral.sh/uv/) and Python 3.11 or later on the same computer. On Windows use native Git and Python 3.13. Sign in to the command-line tools of the coding apps you choose. To receive a handover, install [Agentelier](https://github.com/agentelier-dev/agentelier/blob/main/GUIDE.md#install) in the destination app and sign in to its desktop client. No Agentelier account is required.

In a local Claude Code chat, review the relay server permission. A browser chat cannot start the local server. If the tools are missing, check that Git, uv and Python are on your PATH, then restart Claude Code. Choose a single edition in a given app. The separate GitHub marketplace build has additional history features.

## Try it

- **Lead** — “Have one agent reproduce a duplicate order and another trace retries. Show me the evidence before editing.” Uses the host’s own subagents by default.
- **Relay** — “Discuss Undo Send with Codex. What happens when the user closes the browser? No code yet.” For edits, name a trusted Git repository and test command. Relay creates a separate worktree from committed HEAD and returns the patch and test results for review.
- **Handover** — “Draft a handover for Codex without opening it.” To transfer, explicitly ask to open the task in the destination. GitHub Copilot and Grok Build require you to confirm the checkout and send the prompt.

## Privacy

The plugin runs a local Python MCP server. uv fetches the locked Python dependencies from PyPI. The server uses Git, the selected coding clients and local subprocesses. No hook changes tool inputs or approves calls. There is no Agentelier cloud service or telemetry.

A discussion sends the task, proposal and replies to the selected providers. A delegated worker can read its worktree, edit files and run tests. Copilot workers use only file tools and rely on Relay for tests. Independent verification runs as your local user, outside the worker’s sandbox. Only use trusted code and commands in an environment without production secrets.

The server passes named profile, display and path settings to local processes. Sign in through each client. Projects that require custom shell variables for tests need a separate local test configuration. This filtering does not restrict filesystem access.

For transfers, the local tool receives the brief, next step, checkout path, project label and source session ID you provide. A draft stays local. A transfer shares a brief or local run reference with the chosen app. This edition has no transcript reader and does not copy the checkout into a handover. Review content before sharing. Only send data you are authorized to share.

Job requests, logs, test results, patches and briefs remain under `~/.local/state/agent-relay/` until you delete them. Uninstalling leaves those files and Git worktrees in place. See [cleanup instructions](https://github.com/agentelier-dev/agentelier/blob/main/SECURITY.md#storage-and-cleanup). Each client controls its own records, billing and privacy settings. See [Anthropic](https://www.anthropic.com/legal/privacy), [OpenAI](https://openai.com/policies/privacy-policy/), [Google](https://policies.google.com/privacy), [Cursor](https://cursor.com/privacy) and [GitHub](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement).

[Support](https://github.com/agentelier-dev/agentelier/issues) · [Report a security issue privately](https://github.com/agentelier-dev/agentelier/security/advisories/new) · [MIT license](LICENSE)
