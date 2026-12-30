# Agentelier Lead

Ask your coding assistant to run a small team and check the result in the same chat.

> Use Lead. Retrying checkout sometimes creates two orders. Have one agent reproduce the bug and another trace the retry. Show me the evidence before anyone edits code.

Lead assigns independent work, keeps the current model unless you choose another, and checks results against the original request. If your app lacks native subagents, Lead explains the limit and can work through the task with you directly.

This standalone edition contains one skill. It needs no separate account, server, hook or command-line install. It doesn't include cross-app Relay or Handover. If you have the full Agentelier plugin, you already have Lead.

## Install

In Claude Code, run `/plugin install agentelier-lead --marketplace agentelier-dev/agentelier`. In Codex, add the `agentelier-dev/agentelier` marketplace and select **Agentelier Lead**. Open a new chat and ask to use Lead.

## Privacy and support

The skill runs as instructions in your chat. It has no separate data storage, analytics or network service. Your host processes the prompts, files and results you choose to share under its own permissions and policies. Native subagents can use your plan's quota.

[Report an issue with synthetic examples](https://github.com/agentelier-dev/agentelier/issues) · [MIT license](LICENSE)
