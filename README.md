[![Agentelier](website/public/brand/social.png)](https://agentelier.dev)

# Agentelier

Bring **Codex, Claude Code and Google Antigravity (AGY)** into the same coding task on your Mac. Start in any of the three. Use one skill, **relay**, to ask a peer for a second opinion, give it a Git worktree to edit and test, or hand the conversation to its desktop app.

[Watch the walkthroughs](https://agentelier.dev) · [Install](#install) · [Try it](#try-it) · [Releases](https://github.com/agentelier-dev/agentelier/releases) · [MIT license](LICENSE)

## Install

You need macOS, Git, [uv](https://docs.astral.sh/uv/), Python 3.11+ and the command-line tools for the agents you want to use (`codex`, `claude`, `agy`). Sign in to those tools and make sure your host can find them on `PATH`. For handovers, install and sign in to the destination desktop app too. Use a local session on the Mac. A browser-only ChatGPT chat cannot start local processes.

Install Agentelier in each client you’ll use to start work or pick up a handover. If you ran the Agent Relay preview, [remove the preview first](#updating-and-removing).

### Codex

```sh
codex plugin marketplace add agentelier-dev/agentelier
codex plugin add agentelier@agentelier
```

### Claude Code

```sh
claude plugin marketplace add agentelier-dev/agentelier
claude plugin install agentelier@agentelier
```

### Antigravity

```sh
git clone https://github.com/agentelier-dev/agentelier.git
cd agentelier
python3 scripts/install_agy.py
```

The installer validates the package and installs its session hook and desktop sidecar. In **Antigravity Desktop → Plugins → Installed → Agentelier**, check the status. Desktop can show **Disabled** even when the CLI reports `enabled: true`. If so, choose **Enable** and review the single `agentelier_relay/relay_context` grant. It lets the receiving conversation read the handover brief and linked history.

## Try it

Open a **fresh local chat** and ask for Relay in plain language. To select the skill directly, use `$agentelier:relay` in Codex, `/agentelier:relay` in Claude Code, or ask for Agentelier’s `relay` skill in AGY.

Try this in Codex with Claude signed in. It needs no project files.

> Use Relay to agree with Claude on a ferry boarding rule. We have ten seats. Groups of six, five and five arrive in that order. Keep groups together. I want to fill the boat but also respect arrival order. Propose a priority rule and show me who boards and why.

For a coding task, open a **trusted Git project** with a Python test suite. Adapt the file and test command to your project. Workers can edit without per-edit prompts. Relay [reruns your test commands as your user](SECURITY.md#before-delegating), outside the worker’s sandbox.

> Use Relay to give Claude and AGY separate worktrees. Have each fix the retry delay in retry.py so it never exceeds 30 seconds, even at attempt 10,000. Add regression tests and run `python3 -m unittest -v`. Allow two attempts each. Compare both patches and test logs here. Leave the changes unmerged.

> Open Claude’s worker in the desktop app.

> Hand this session to AGY in Claude’s worktree. Highlight my original request and your recommendation. Link both reviews. Ask AGY to check the boundary at 30 seconds before changing anything.

## What happens during a run

**Discussion.** The current agent participates in the conversation. Each peer gets the task, proposal and attributed turns. A revision clears every vote. Agreement requires an explicit vote from everyone, including the author, on the same revision. If the agents reach the turn limit without agreement, you get `unresolved`. The default limit is nine turns and the maximum is 15. For a single written critique, use `delegate`. Both modes start peers in temporary directories, so include the details they need.

**Implementation.** Each `worktree` starts at committed `HEAD` on a new `relay/<agent>-<id>` branch. Uncommitted files and ignored dependencies stay in the original checkout. Choose tests that run in a fresh checkout. The worker edits and tests its copy. Relay saves its patch, then runs your test commands independently. A `review` result means the checkout changed and checks passed. You decide what to integrate.

**Retries.** A worker gets one attempt by default. Supply a concrete `goal` and set `max_attempts` to two or three total attempts for a retry after ordinary test failures. Each retry uses a fresh session of the same provider in the same checkout. Timeouts, launch failures, branch changes or files changed by verification stop the loop. Each attempt has 20 minutes for the worker and 10 minutes per independent test. This creates no recurring schedule.

**Review.** Ask for the patch, each test’s exit code and log, and any changes caused by verification. Failed runs can leave useful edits. Relay keeps the checkout for inspection and leaves merging, pushing and deployment to you.

## Desktop sessions and handovers

Search for a title like **Relay · Moon Ferry · Claude → AGY · Handover**. Give a short project label to make it easy to find. Look under **Relay** in Codex, **Recents** in Claude or the sidecar’s project in Antigravity.

| Request | What to expect |
| --- | --- |
| Delegate a worker | Runs in the background. The native CLI session may still appear in history. |
| Show a worker | Opens the result after testing. You can also ask later. Codex and Claude reuse the worker session. AGY opens a linked review chat. |
| Hand over | Always requests a new conversation in the destination app. The receiver continues in the checkout you choose. |
| Prepare an offline draft | Saves the handover locally without contacting the recipient. |

The receiver starts with a session reference, a local history link, the checkout, a short summary, next steps and up to four excerpts from visible messages. By default Relay picks the latest user and assistant messages. You can ask for specific highlights or none. The history export excludes private reasoning, raw tool streams and attachments. Visible messages can still contain sensitive information. Check [what gets stored](SECURITY.md) before sharing.

Avoid editing the same checkout from both sessions. `open_requested` means the app launcher accepted the request. Confirm the title in the app. AGY reports `spawned` after creating a conversation and may ask for workspace access. For `unavailable`, check the app and sidecar. For `uncertain`, check for an existing conversation before retrying. Remote pairing and approvals stay in the native apps.

## Run IDs and evidence

Save the run ID. Worktree jobs and handovers survive a chat restart. Discussions and text assignments live in the current MCP process, which holds up to 64 runs. The [relay skill](plugins/agentelier/skills/relay/SKILL.md) documents tool arguments and review steps.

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
- For `handover`, take `source_session` from `printenv CODEX_THREAD_ID` in the original Codex thread. Claude and AGY hooks supply it automatically. Set `source_dir` if continuing in another checkout. Include completed reviews via `related_ids`. Read `brief`, then `context` or specific `message-N` sections as needed. Only `prepare_handover` creates an offline draft.

</details>

## Updating and removing

Finish active discussions, save durable run IDs and start a fresh chat after changes. Restart the desktop app if it still shows an old version.

**Moving from the preview?** Remove `agent-relay@relay-local` and its `relay-local` marketplace from any host where you installed them. In AGY use `agy plugin uninstall agent-relay` to release the shared socket. Saved jobs stay in place.

| Client | Update | Check installation |
| --- | --- | --- |
| Codex | `codex plugin marketplace upgrade agentelier` then `codex plugin add agentelier@agentelier` | `codex plugin list --marketplace agentelier --json` |
| Claude | `claude plugin marketplace update agentelier` then `claude plugin update agentelier@agentelier` | `claude plugin list --json` |
| AGY | In the cloned repo, run `git pull --ff-only` then `python3 scripts/install_agy.py`. Toggle the plugin off and on to reload the sidecar. | `agy plugin list --json` and [check Desktop](#antigravity) |

To uninstall, run only the lines for your client.

```sh
codex plugin remove agentelier@agentelier
codex plugin marketplace remove agentelier

claude plugin uninstall agentelier@agentelier
claude plugin marketplace remove agentelier

agy plugin uninstall agentelier
```

Local reports and worktrees remain in `~/.local/state/agent-relay/`. See [storage and cleanup](SECURITY.md#storage-and-cleanup) and [contributing](CONTRIBUTING.md).
