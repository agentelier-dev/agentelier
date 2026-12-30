# Contributing to Agentelier

Start with a small reproducible example. For a bug, include the operating system and client versions, the source and destination agents, what you expected and the result status. Use synthetic data. Keep real session IDs, local paths and raw logs out of public issues. [Report security issues privately](SECURITY.md).

## Plugin checks

From the repository root, use Git and [uv](https://docs.astral.sh/uv/). The server declares dependencies in [server.py](plugins/agentelier/server.py). Export the committed lockfile so tests use the same versions. CI runs the offline tests on macOS, Linux and Windows with Python 3.13. The commands below use Bash, including Git Bash on Windows.

```sh
mkdir -p .local
uv export --script plugins/agentelier/server.py --locked --output-file .local/requirements.txt
PYTHONPATH=plugins/agentelier uv run --no-project --python 3.13 \
  --with-requirements .local/requirements.txt python -m unittest discover -s tests -v
uvx --from ruff==0.12.4 ruff check plugins scripts tests plugins/agentelier/.claude-plugin/session.py
uvx --from ruff==0.12.4 ruff format --check plugins scripts tests plugins/agentelier/.claude-plugin/session.py
```

Tests stub the paid providers. They exercise real Git worktrees, local subprocesses, Unix sockets and Windows named pipes. Desktop launch tests use stand-ins. If you change server dependencies, run `uv lock --script plugins/agentelier/server.py` and include the updated lockfile.

Copilot reads [its native catalog](.github/plugin/marketplace.json) before the Claude catalog. Update the matching entry when bumping either plugin version. To check discovery from a clean Copilot profile, run `copilot plugin marketplace add .` at the repository root, then `copilot plugin marketplace browse agentelier --json`.

For changes to the plugin manifests, use the relevant client validators when available.

```sh
claude plugin validate . --strict
claude plugin validate plugins/agentelier --strict
claude plugin validate plugins/agentelier-lead --profile directory --strict
python3 scripts/install_agy.py --validate-only
grok plugin validate plugins/agentelier
```

For release packages, use a clean checkout and create `.local` first. The Antigravity installer validates the staged folder and the ZIP with the native CLI. The portable Lead ZIP has a root manifest and one skill, with no executable code, server or hooks.

```sh
git archive --format=zip --prefix=agentelier/ --output=.local/agentelier.zip HEAD -- \
  .agents .claude-plugin .cursor-plugin .github/plugin plugins scripts tests examples \
  CONTRIBUTING.md GUIDE.md LICENSE README.md SECURITY.md website/public/brand/social.png website/public/install.md
python3 scripts/install_agy.py --archive .local/agentelier-antigravity.zip
python3 scripts/package_lead.py .local/agentelier-lead.zip
git archive --format=zip --output=.local/agentelier-lead-claude.zip HEAD:plugins/agentelier-lead .claude-plugin skills README.md LICENSE
```

Keep the standalone Lead icon at Claude’s default location without naming it in any manifest. Claude checks every file in that folder, including other apps’ manifests. The OpenAI ZIP adds its own image references at packaging time.

The `claude-directory` branch contains a separate build of all three skills for review. Its handovers share an explicit brief and session ID. It omits transcript readers, hooks and checkout snapshots. Stage into a new directory and validate before publishing the generated files at the root of that branch.

```sh
uv lock --project scripts/claude_directory --check --no-config
python3 scripts/package_claude.py .local/claude-directory
claude plugin validate .local/claude-directory --profile directory --strict
```

To test a local build, add this checkout as the marketplace with `codex plugin marketplace add "$PWD"` or `claude plugin marketplace add "$PWD"`. Use a profile without the published marketplace of the same name. Follow the remaining [installation steps](GUIDE.md#install). For AGY, run the installer in this checkout. For GitHub Copilot, start a local test session from the repository root with `copilot --plugin-dir ./plugins/agentelier`.

## Checking a client integration

Live sessions use real provider accounts and quota. Use a disposable Git repository with a committed fixture, a failing test and no credentials. Check the directions affected by the change.

- For discussions, revise the proposal and verify earlier votes no longer count.
- For workers, check the source checkout stayed unchanged. Compare the saved patch and independent test logs with the worker report. Test both a background run and a request to show the completed worker.
- For handovers, check the title and ID in the destination app. Verify the brief points to the exact source session, selected visible messages and intended checkout. For Grok Build and GitHub Copilot verify the prompt, selected local checkout and resulting conversation manually. Test alongside an imported Claude plugin with the same skill name.

## Website

Use Node.js 24 and the pnpm version pinned in [website/package.json](website/package.json).

```sh
cd website
pnpm install --frozen-lockfile
pnpm build
pnpm dev
```

For interaction changes, check mobile and desktop widths, keyboard navigation, reduced motion and video playback.

## Pull requests

Keep the change focused, explain the behavior it affects and list checks you ran. Include a regression test for behavior changes. Update the affected [skills](plugins/agentelier/skills) and public docs when changing a tool contract or setup step. Mark any live client checks you could not run.
