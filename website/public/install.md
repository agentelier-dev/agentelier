# Install Agentelier

These instructions are for a coding agent with local shell access on macOS, Linux or Windows x64. The official repository is [agentelier-dev/agentelier](https://github.com/agentelier-dev/agentelier). Install the native plugin so the three skills, local MCP server and client hooks work together.

## Choose the target

- If the user asked to install, run the steps yourself. If they only asked about setup, explain it.
- Use the app running this chat unless the user named other targets. Install only in the requested clients. Ask which one if you cannot identify the host. A browser-only chat needs a local coding session.
- Check Git, [uv](https://docs.astral.sh/uv/), Python 3.11+ and the requested client on `PATH`. Grok Build Desktop uses its own installer and can be set up without the Grok CLI. Report missing prerequisites. Keep normal approvals enabled. Leave sign-in and permission prompts to the user.
- On Windows, use native Git, uv and Python 3.13 in PowerShell. Keep all clients and the workspace in the same environment. On Linux, check for a graphical session before offering to open desktop chats. [Platform details](https://github.com/agentelier-dev/agentelier/blob/main/GUIDE.md#platform-support).
- Run the relevant checks below before and after installation. If Agentelier is already enabled with Lead, Relay and Handover and its server is working, skip installation. Reuse the official marketplace if present. For older versions or the Agent Relay preview, follow [the update steps](https://github.com/agentelier-dev/agentelier/blob/main/GUIDE.md#updating-and-removing). Preserve other plugins and local edits.

## Codex

Check `codex plugin marketplace list --json`. Run the first command only if the marketplace is missing.

```sh
codex plugin marketplace add agentelier-dev/agentelier
codex plugin add agentelier@agentelier
codex plugin list --marketplace agentelier --json
```

Verify that `agentelier@agentelier` is installed and enabled.

## Claude Code

Check `claude plugin marketplace list --json`. Run the first command only if the marketplace is missing.

```sh
claude plugin marketplace add https://github.com/agentelier-dev/agentelier.git
claude plugin install agentelier@agentelier
claude plugin details agentelier@agentelier
```

Verify all three skills and the `relay` server. Check enabled status with `claude plugin list --json`.

## GitHub Copilot

Check `copilot --version`, `copilot plugin marketplace list --json` and `copilot plugin list --json`. Use the current GitHub Copilot CLI. Add the marketplace only if missing. Choose the full `agentelier` package for cross-app work.

```sh
copilot plugin marketplace add agentelier-dev/agentelier
copilot plugin install agentelier@agentelier
copilot plugin list --json
copilot mcp list --json
```

Verify Agentelier is enabled and provides the local `relay` server. Keep server arguments and environment settings private. In the Copilot app, check **Customize → Installed → relay** for **Connected**. If the app uses a separate plugin list, add the same marketplace and enable Agentelier there.

If the app cannot find `uv` on macOS or Linux, follow [local desktop setup](#local-desktop-setup).

For a handover, select the reported local folder and turn off **Workspace → New worktree** before sending the prompt. [Desktop instructions](https://github.com/agentelier-dev/agentelier/blob/main/GUIDE.md#desktop-sessions-and-handovers).

## Local desktop setup

Check the requested app first. If installation is needed, use a clean checkout of the official repo or clone it once in a new temporary directory outside the user’s project.

```sh
git clone --depth 1 https://github.com/agentelier-dev/agentelier.git
cd agentelier
```

Run only the step for the requested app, from the checkout root.

- **GitHub Copilot** — Only if the app cannot find `uv` on macOS or Linux, run `uv run --no-project --python 3.13 python -X utf8 scripts/configure_copilot.py` in a terminal with the tools on `PATH`. This updates only Agentelier’s local MCP and Bash hook settings. Append `--restore` to undo. Restart Copilot if needed and check the connection again.
- **Antigravity** — Run `uv run --no-project --python 3.13 python -X utf8 scripts/install_agy.py`, then `agy plugin list --json`. Check the three skills and the `relay` server. In **Plugins → Installed → Agentelier**, check **MCP** for the relay tools and **Automations** for the running listener. Leave any permission review to the user. If Desktop cannot find `uv` on macOS or Linux, rerun the installer from a terminal that can find `uv` and the coding CLIs. It records local tool paths for this plugin only.
- **Grok Build Desktop** — Run `uv run --no-project --python 3.13 python -X utf8 scripts/install_grok.py`. Check for all three skills in `~/.cursor/plugins/local/agentelier-grok/skills/`. After reload, check **Customize → Manage installed plugins → Agentelier Grok**. An imported Claude plugin can appear separately.

## Grok CLI

For a Grok terminal host, check `grok plugin details agentelier`. If missing, have the user [review the plugin](https://github.com/agentelier-dev/agentelier/tree/main/plugins/agentelier) and approve trusting its server and skills before using `--trust`.

```sh
grok plugin install 'agentelier-dev/agentelier#plugins/agentelier' --trust
grok plugin details agentelier
```

Background Grok work needs a separate `grok login`. Installing the CLI plugin is only necessary to start Agentelier from a Grok CLI chat.

## Confirm the result

Report the installed version and enabled status for each requested app. Distinguish files on disk from a loaded plugin. Name any remaining sign-in, approval or reload step. Do not start a paid task or a handover to test installation.

Tell the user to open a fresh local chat and look for **Lead**, **Relay** and **Handover**. To work with another agent, sign in to that agent’s CLI. To receive a handover, install Agentelier and sign in to the destination desktop app too. [Try an example](https://github.com/agentelier-dev/agentelier/tree/main/examples).
