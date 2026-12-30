# Agentelier

Work with Codex, Claude Code, Antigravity, Grok Build and GitHub Copilot from the chat you already use.

- **Lead** splits a task among agents and checks their combined work. Try “Have one agent reproduce a duplicate order and another trace the retry. Show me what they find before editing.”
- **Relay** brings another agent into a discussion or gives it a Git worktree to edit and test. Try “Discuss a 10-second Undo Send button with Claude Code. What happens if I close the tab? No code yet.”
- **Handover** continues work in another app with a short brief and a reference to the source chat. Try “Prepare a handover to Codex for review. Don’t open it yet.”

## Setup

Use a trusted checkout on macOS, Linux or Windows with Git, [uv](https://docs.astral.sh/uv/), Python 3.11+ and the signed-in CLIs of the agents you want to involve. Install the plugin in each participating app. In Claude Code, run `/plugin install agentelier --marketplace agentelier-dev/agentelier`. See the [setup guide](https://github.com/agentelier-dev/agentelier/blob/main/GUIDE.md#install) for the other apps.

In GitHub Copilot CLI, run `copilot plugin marketplace add agentelier-dev/agentelier` and `copilot plugin install agentelier@agentelier`. Try “Use Relay to discuss a retry delay with Codex. How do we avoid retrying early?”

Open a fresh chat after installation. Review the local relay server and any hook or history permissions. Desktop transfers need a signed-in destination app. Background workers stay in the background unless you ask to see them.

## Access and data

The local MCP server runs discussions, worktrees, verification commands and handovers. Native hooks identify the current chat for transfers. The selected providers receive the context you share and apply their own billing and data policies. Local run data can include visible chat history, patches and logs. Independent test commands run as your user outside the worker’s sandbox. Only use trusted code and commands.

[Permissions and cleanup](https://github.com/agentelier-dev/agentelier/blob/main/SECURITY.md) · [Support](https://github.com/agentelier-dev/agentelier/issues) · [MIT](https://github.com/agentelier-dev/agentelier/blob/main/LICENSE)
