# Agentelier guide

## Install

Paste this into a local Codex, Claude Code, Antigravity, Grok Build or GitHub Copilot chat on macOS, Linux or Windows.

```text
Install this plugin from https://agentelier.dev/install.md
```

Your agent checks prerequisites, installs the plugin in the current app and verifies the result. To include other apps, add “Set it up in Codex and Claude Code” or name the ones you want. You handle sign-in and approvals.

Open a fresh chat and look for **Lead**, **Relay** and **Handover**. [Try a task](#try-it) or [read the instructions your agent follows](website/public/install.md).

### Standalone Lead

For coordination inside one app, install **Agentelier Lead**. It uses the host’s own subagents where available and needs no server, hook or second subscription. The full **Agentelier** plugin already includes Lead and adds cross-app Relay and Handover. Pick one edition.

- **Claude** — [Get Lead from the Claude directory](https://claude.ai/customize/plugins/id/ef2a796e-ffcc-4ec2-9436-a0a2519a2833%40anthropic-plugin-directory?via=directory) or run `/plugin install agentelier-lead --marketplace agentelier-dev/agentelier` in Claude Code.
- **Codex** — In a terminal, add the marketplace once with `codex plugin marketplace add agentelier-dev/agentelier`, then run `codex plugin add agentelier-lead@agentelier`.
- **GitHub Copilot** — Add the same marketplace with `copilot plugin marketplace add agentelier-dev/agentelier`, then run `copilot plugin install agentelier-lead@agentelier`.

Start a new chat and ask “Use Lead to reproduce a duplicate order and trace the retry path in parallel. Report before editing.” [See what the standalone skill does](plugins/agentelier-lead).

### Platform support

Discussions, Git worktrees and offline handover drafts run locally. Use one OS and user account for the checkout, plugin and signed-in CLIs. Windows and WSL have separate session histories.

- **Windows x64** — Use native Git for Windows and `uv` in PowerShell. Use Python 3.13 (`uv python install 3.13`) and keep your profile on a volume with Windows file permissions.
- **Linux** — Terminal work can run headless. Opening a chat needs a graphical desktop. Install `xdg-open` and an app registered for the destination link scheme (`codex://` or `ghapp://`).
- **Desktop handovers** — Install and sign in to the destination app where available. If it cannot open, check the reported status and session ID before retrying. You can resume an existing session with `codex resume <id>` or `claude --resume <id>`. On Linux and Windows, set `AGENTELIER_AGY_APP` or `AGENTELIER_GROK_APP` to the full executable path if the launcher is outside the usual locations.

### Manual setup

<details>
<summary>Show prerequisites and terminal commands by app</summary>

You’ll need Git, [uv](https://docs.astral.sh/uv/), Python 3.11+ and the signed-in CLIs you plan to use on your `PATH`. Install the plugin in each app that starts work or receives a handover. For handovers, sign in to the destination desktop app too. If you ran the Agent Relay preview, [remove the preview first](#updating-and-removing).

#### Codex

```sh
codex plugin marketplace add agentelier-dev/agentelier
codex plugin add agentelier@agentelier
```

#### Claude Code

Run `/plugin install agentelier --marketplace agentelier-dev/agentelier` in chat, or use the terminal.

```sh
claude plugin marketplace add https://github.com/agentelier-dev/agentelier.git
claude plugin install agentelier@agentelier
```

#### GitHub Copilot

**Copilot app** — [Add the Agentelier marketplace](https://github.com/copilot/app/launch?open=ghapp%3A%2F%2Fplugins%2Fmarketplace%2Fadd%3Fsource%3Dagentelier-dev%252Fagentelier), then [install the full plugin](https://github.com/copilot/app/launch?open=ghapp%3A%2F%2Fplugins%2Finstall%3Fsource%3Dagentelier%2540agentelier). Confirm each step in **Customize**. If the marketplace is already there, skip the first step.

**VS Code** — [Install Agentelier in Copilot](https://vscode.dev/redirect?url=vscode%3A%2F%2Fchat-plugin%2Finstall%3Fsource%3Dagentelier-dev%252Fagentelier%26plugin%3Dagentelier). If you already installed it with the CLI, look in **Agent Customizations → Plugins** first.

**Terminal** — Sign in to the current [GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/cli-getting-started) and run these commands.

```sh
copilot plugin marketplace add agentelier-dev/agentelier
copilot plugin install agentelier@agentelier
copilot plugin list --json
```

In a new local session, try “Use Relay to discuss with Codex how to round retry delays so we never retry early.” Workers use the CLI. Receiving a handover in the [Copilot app](https://github.com/github/app/releases) requires the full plugin there too.

**If the app can’t find `uv`** — Check **Customize → Installed → relay** for **Connected**. On macOS and Linux, the app may have a shorter `PATH` than your terminal. Run these commands in a terminal that can find `uv` and your coding CLIs. If you have a current Agentelier checkout, run just the last command from its root.

```sh
git clone --depth 1 https://github.com/agentelier-dev/agentelier.git
cd agentelier
uv run --no-project --python 3.13 python -X utf8 scripts/configure_copilot.py
```

This saves tool directories in the installed plugin’s MCP and Bash hook settings only. Restart Copilot if needed and check **Connected** again. Rerun after moving a tool or if an update resets the paths. Append `--restore` to restore the original settings.

#### Antigravity

On macOS and Linux, the desktop app can have a different `PATH` from your terminal. Use the installer below to save the locations of `uv` and your coding tools in Agentelier’s local configuration. Rerun it if you move a tool or install another client.

```sh
git clone https://github.com/agentelier-dev/agentelier.git
cd agentelier
uv run --no-project --python 3.13 python -X utf8 scripts/install_agy.py
```

Open **Plugins → Installed → Agentelier** in Antigravity Desktop. If disabled, choose **Enable** and review the `agentelier_relay/relay_context` permission for reading handover briefs and linked history. Check **MCP** for the relay tools and **Automations → Agentelier** for a running handover listener. The CLI can show `enabled: true` even when Desktop cannot start the server.

If the desktop app already finds `uv` and the coding CLIs, you can also unzip [the portable Antigravity package](https://github.com/agentelier-dev/agentelier/releases/latest/download/agentelier-antigravity.zip) into an empty folder and run `agy plugin install <folder>`. Use the folder containing `plugin.json`.

#### Grok Build

For [Desktop](https://cursor.com/download), reuse the Agentelier clone if you already have one. Otherwise, run all three commands.

```sh
git clone https://github.com/agentelier-dev/agentelier.git
cd agentelier
uv run --no-project --python 3.13 python -X utf8 scripts/install_grok.py
```

Reload the app and check **Customize → Manage installed plugins → Agentelier Grok**. Choose **Agentelier Grok** if an imported Claude plugin appears too.

For background work, sign in separately to the [Grok CLI](https://github.com/xai-org/grok-build) with `grok login`. Use the `grok` executable. Desktop and CLI have separate histories.

To start Agentelier from a Grok CLI chat, [review the plugin](plugins/agentelier) first. The `--trust` flag approves its local MCP server and skills. Normal tool approvals remain in place.

```sh
grok plugin install 'agentelier-dev/agentelier#plugins/agentelier' --trust
```

Check with `grok plugin details agentelier`. If your host’s strict sandbox prevents the local server from starting, use the desktop plugin where permitted. Delegated Grok workers still request the strict sandbox.

</details>

## Try it

Open a **fresh local chat**. Ask for Lead, Relay or Handover by name in any client.

| What you want | Codex | Claude Code |
| --- | --- | --- |
| Coordinate several agents and check the result | `$agentelier:lead` | `/agentelier:lead` |
| Discuss a plan or delegate a task | `$agentelier:relay` | `/agentelier:relay` |
| Continue the task in another app | `$agentelier:handover` | `/agentelier:handover` |

> Use Lead. Search got slower after the last release. Have agents compare two fixes against the current version on the same queries. Report latency and missed results. Leave my branch alone.

Lead uses the current chat’s model for workers and reviewers unless you ask otherwise. For example, “Have Claude review the fix” changes only the review assignment. Relay connects to the requested app, which controls model selection. Persistent goals depend on the host. Say “investigate and report only” to keep the team read-only.

[Discuss Undo Send with Claude](examples#discussion) or [hand over the unfinished feature](examples#handover).

## What happens during a run

**Discussion.** The current agent participates in the conversation. Each peer gets the task, proposal and attributed turns. A revision clears every vote. Agreement requires an explicit vote from everyone, including the author, on the same revision. If the agents reach the turn limit without agreement, you get `unresolved`. The default limit is nine turns and the maximum is 15. For a single written critique, use `delegate`. Both modes start peers in temporary directories, so include the details they need.

**Implementation.** Each `worktree` starts at committed `HEAD` on a new `relay/<agent>-<id>` branch. Uncommitted files and ignored dependencies stay in the original checkout. Choose tests that run in a fresh checkout. Relay saves the worker’s patch, then runs your test commands independently. Copilot workers use file tools only and leave test execution to Relay. A `review` result means the checkout changed and checks passed. You decide what to integrate.

**Retries.** A worker gets one attempt by default. Supply a concrete `goal` and set `max_attempts` to two or three total attempts for a retry after ordinary test failures. Each retry uses a fresh session of the same provider in the same checkout. Timeouts, launch failures, branch changes or files changed by verification stop the loop. Each attempt has 20 minutes for the worker and 10 minutes per independent test. This creates no recurring schedule.

**Review.** Ask for the patch, each test’s exit code and log, and any changes caused by verification. Failed runs can leave useful edits. Relay keeps the checkout for inspection and leaves merging, pushing and deployment to you.

## Desktop sessions and handovers

Search for a title like **Relay · Undo Send · Codex → Claude · Handover**. Give a short project label to make it easy to find. Look under **Relay** in Codex, **Recents** in Claude or the sidecar’s project in Antigravity.

| Request | What to expect |
| --- | --- |
| Delegate a worker | Runs in the background. The native CLI session may still appear in history. |
| Show a worker | Opens the result after testing. You can also ask later. Codex and Claude reuse the worker session. AGY opens a linked review chat. Grok Build and GitHub Copilot prompt you to create a linked review chat. |
| Hand over | Always requests a new conversation in the destination app. The receiver continues in the checkout you choose. |
| Prepare an offline draft | Saves the handover locally without contacting the recipient. |

**Receiving in Grok Build.** A [native prompt link](https://docs.grok.com/build/agents-window/reference/deeplinks) asks you to choose **Create Chat**. After that, choose the local computer and select the reported checkout in the project picker. Grok can default to the previous project. Review the filled prompt and send it. Use **Chat actions → Rename** with the suggested Relay title. The result is `confirmation_required` until you take these steps. Relay does not receive a desktop ID or a delivery receipt from the link. If the prompt is missing, paste the returned prompt into a new local chat in that checkout.

**Receiving in GitHub Copilot.** Save any unsent text first. Choosing **Allow** on the [native prompt link](https://docs.github.com/en/copilot/how-tos/github-copilot-app/open-with-deep-links) fills in the prompt. You still need to send it.

1. Choose **This computer** and **Interactive** mode. Under **Repository**, select the exact folder in the handover report.
2. Under **Workspace**, turn off **New worktree** and check the branch. A fresh worktree leaves uncommitted changes behind.
3. Send the prompt. Review the request to read the brief with `relay_context`. Use **Session actions → Rename** for the suggested Relay title.

Check the reply in the app. Relay reports `confirmation_required` because the link provides no delivery receipt.

If the app is unavailable or signed out, open the reported checkout in a terminal. Start `copilot --name "Relay · Retry clock · Codex → Copilot · Handover"` with the suggested title for your task. Paste the returned prompt in that session with Agentelier enabled. Use one receiver so two sessions never edit the same checkout.

The receiver starts with a session reference, the checkout, a short summary and next steps. When local history is available, Relay links it and includes up to four excerpts from visible messages. By default it picks the latest user and assistant messages. You can ask for specific highlights or none. The history export excludes private reasoning, raw tool streams and attachments. Visible messages can still contain sensitive information. Check [what gets stored](SECURITY.md) before sharing.

Avoid editing the same checkout from both sessions. `open_requested` means the app launcher accepted the request. Confirm the title in the app. AGY reports `spawned` after creating a conversation and may ask for workspace access. For `unavailable`, check the app and sidecar. For `uncertain`, check for an existing conversation before retrying. Remote pairing and approvals stay in the native apps.

## Run IDs and evidence

Save the run ID. Worktree jobs and handovers survive a chat restart. Discussions and text assignments live in the current MCP process, which holds up to 64 runs. [Relay](plugins/agentelier/skills/relay/SKILL.md) covers assignments and review. [Handover](plugins/agentelier/skills/handover/SKILL.md) covers sending and receiving a brief.

<details>
<summary>Calling the MCP tools directly</summary>

Use `discuss` and `reply` to reach a decision. Pass its `agreement_id` to `delegate` or `worktree` to attach the final proposal. For a coding task, call `worktree` with an absolute Git root and 1–12 test commands as argument arrays.

```json
{
  "host": "codex",
  "agent": "claude",
  "label": "Retry policy",
  "repo": "/absolute/path/to/repo",
  "task": "Cap retry delays in retry.py at 30 seconds. Add a regression test.",
  "tests": [["python3", "-m", "unittest", "-v"]],
  "goal": "The suite passes, including the attempt 10000 case.",
  "max_attempts": 2
}
```

- Poll `check(run_id)` while `running`. Use `cancel` to stop. Set `desktop=true` to show a worker on completion or call `open_worker(run_id)` later.
- Fetch `relay_context` sections `report`, `patch` and `test-1` through `test-12`. Pass `next_offset` as `offset` until null. For partial staging, inspect `staged`, `unstaged` and `untracked`. Inspect `unrepresented` paths directly and review `verification_changed` separately.
- For `handover`, take `source_session` from `printenv CODEX_THREAD_ID` in the original Codex thread. Claude, AGY and Grok Build use a native hook or the Grok CLI session ID. If unavailable, supply the exact source UUID. Grok desktop sources link to the conversation ID and visible local history. Grok CLI sources include a resume command. Set `source_dir` if continuing in another checkout. Include completed reviews via `related_ids`. Read `brief`, then `context` or specific `message-N` sections as needed. Only `prepare_handover` creates an offline draft.
- For GitHub Copilot use `copilot` as the provider. The CLI hook supplies the active UUID for a handover or draft. If needed, use `/session id` and supply the UUID explicitly. Resume the CLI session with `copilot --resume=<id>` in its checkout. In the desktop app, choose **Session actions → Copy session ID**. Supply `ghapp://sessions/<copied-id>` as `source_session` to share just the brief and reference, without exporting a transcript.

</details>

## Updating and removing

Finish active discussions, save durable run IDs and start a fresh chat after changes. Restart the desktop app if it still shows an old version.

**Moving from the preview?** Remove `agent-relay@relay-local` and its `relay-local` marketplace from any host where you installed them. In AGY use `agy plugin uninstall agent-relay` to release the shared socket. Saved jobs stay in place.

| Client | Update | Check installation |
| --- | --- | --- |
| Codex | `codex plugin marketplace upgrade agentelier` then `codex plugin add agentelier@agentelier` | `codex plugin list --marketplace agentelier --json` |
| Claude | `claude plugin marketplace update agentelier` then `claude plugin update agentelier@agentelier` | `claude plugin list --json` |
| GitHub Copilot | `copilot plugin marketplace update agentelier` then `copilot plugin update agentelier@agentelier` | `copilot plugin list --json` |
| AGY | In the cloned repo, run `git pull --ff-only` then `uv run --no-project --python 3.13 python -X utf8 scripts/install_agy.py`. Toggle the plugin off and on to reload the sidecar. | `agy plugin list --json` and [check Desktop](#antigravity) |
| Grok Build Desktop | In the clone, run `git pull --ff-only` then `uv run --no-project --python 3.13 python -X utf8 scripts/install_grok.py`. Reload the app. | Customize → Manage installed plugins → Agentelier Grok |
| Grok CLI | `grok plugin update agentelier` | `grok plugin details agentelier` |

To uninstall, run only the lines for your client.

```sh
codex plugin remove agentelier@agentelier
codex plugin marketplace remove agentelier

claude plugin uninstall agentelier@agentelier
claude plugin marketplace remove agentelier

copilot plugin uninstall agentelier@agentelier
copilot plugin marketplace remove agentelier

agy plugin uninstall agentelier

uv run --no-project --python 3.13 python -X utf8 scripts/install_grok.py --uninstall
grok plugin uninstall agentelier
```

Local reports and worktrees remain in `~/.local/state/agent-relay/`. See [storage and cleanup](SECURITY.md#storage-and-cleanup) and [contributing](CONTRIBUTING.md).
