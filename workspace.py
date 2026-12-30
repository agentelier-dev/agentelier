# ABOUTME: Delegates edits to a provider in an isolated branch and verifies the checkout.
# ABOUTME: Captures the starting commit, review patch and exact test exit codes.

import asyncio
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from process_env import agent_environment, job_environment
from runtime import spawn, stop_group

from jobs import progress, write_json
from session_titles import set_title
from worker import run_agent


def git(repo, *args, output=subprocess.PIPE, allow=(0,)):
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        stdout=output,
        stderr=subprocess.PIPE,
        timeout=120,
        env=job_environment(),
    )
    if result.returncode not in allow:
        detail = result.stderr.decode(errors="replace").strip()[-1024:]
        raise ValueError(f"Git {args[0]} failed (exit {result.returncode}): {detail}")
    return result.stdout


def revision(repo):
    return git(repo, "rev-parse", "--verify", "HEAD").decode().strip()


def names(data):
    return [os.fsdecode(item) for item in data.split(b"\0") if item]


def pending(repo):
    data = git(
        repo,
        "--no-optional-locks",
        "status",
        "--porcelain=v2",
        "-z",
        "--no-renames",
        "--untracked-files=all",
        "--ignore-submodules=none",
    )
    # Porcelain v2 has fixed columns before the literal path for each record type.
    for record in names(data):
        *fields, name = record.split(" ", {"1": 8, "u": 10, "?": 1}[record[0]])
        yield name, fields


def current_branch(repo):
    return git(repo, "branch", "--show-current").decode().strip()


def verification_state(repo):
    # Git includes index object IDs but no worktree content IDs in status records.
    repo = repo.resolve()
    state = {}
    for name, fields in pending(repo):
        file = repo / name
        if (
            fields[0] == "?" or fields[1][1] not in ".D"
        ) and file.parent.resolve().is_relative_to(repo):
            if file.is_symlink():
                fields.append(os.readlink(file))
            elif file.is_file():
                with file.open("rb") as stream:
                    fields.append(os.fstat(stream.fileno()).st_mode & 0o100)
                    fields.append(hashlib.file_digest(stream, "sha256").digest())
        state.setdefault(name, []).append(fields)
    return state


def verification_changes(repo, before):
    after = verification_state(repo)
    return sorted(
        name
        for name in before.keys() | after.keys()
        if before.get(name) != after.get(name)
    )


def review(repo, base, folder):
    repo = repo.resolve()
    info = dict(
        path=str(repo),
        branch=current_branch(repo),
        head=revision(repo),
        staged=[],
        unstaged=[],
        untracked=[],
    )
    unrepresented = []
    for name, fields in pending(repo):
        if fields[0] == "?":
            info["untracked"].append(name)
            continue
        if fields[1][0] != ".":
            info["staged"].append(name)
        if fields[1][1] != ".":
            info["unstaged"].append(name)
        if fields[0] == "u" or fields[2].startswith("S"):
            unrepresented.append(name)

    flags = (
        "--binary",
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "--ignore-submodules=none",
        "--no-color",
        "--src-prefix=a/",
        "--dst-prefix=b/",
    )
    files = names(git(repo, "diff", "--name-only", "--no-renames", "-z", base, "--"))
    patch = folder / "changes.patch"
    patches = {
        key: str(folder / f"{key}.patch") for key in ("staged", "unstaged", "untracked")
    }
    for section, args in (("staged", ("--cached",)), ("unstaged", ())):
        with Path(patches[section]).open("wb") as stream:
            git(repo, "diff", *flags, *args, "--", output=stream)
    with (
        Path(patches["untracked"]).open("w+b") as additions,
        patch.open("wb") as stream,
    ):
        git(repo, "diff", *flags, base, "--", output=stream)
        for name in info["untracked"]:
            file = repo / name
            if not file.parent.resolve().is_relative_to(repo) or not (
                file.is_symlink() or file.is_file()
            ):
                unrepresented.append(name)
                continue
            git(
                repo,
                "diff",
                "--no-index",
                *flags,
                "--",
                os.devnull,
                name,
                output=additions,
                allow=(0, 1),
            )
        additions.seek(0)
        shutil.copyfileobj(additions, stream)
    changed = dict.fromkeys(
        files + info["staged"] + info["unstaged"] + info["untracked"]
    )
    return dict(
        checkout=info,
        changed=list(changed),
        patch=str(patch),
        patches=patches,
        unrepresented=list(dict.fromkeys(unrepresented)),
    )


def validate_tests(tests):
    if not tests or len(tests) > 12:
        raise ValueError("Supply 1–12 local test commands, each as an argv array.")
    for argv in tests:
        if not argv or not argv[0].strip() or any("\0" in arg for arg in argv):
            raise ValueError("Each test needs an executable and valid arguments.")


def validate_goal(goal, max_attempts):
    if type(max_attempts) is not int or not 1 <= max_attempts <= 3:
        raise ValueError("Use 1–3 total attempts.")
    if not isinstance(goal, str) or len(goal) > 1200 or (goal and not goal.strip()):
        raise ValueError("Supply a nonblank goal of at most 1200 characters.")
    if max_attempts > 1 and not goal:
        raise ValueError("Supply an explicit goal to allow retries.")


async def verify(repo, argv, log):
    started = time.monotonic()
    code = error = None
    timed_out = False
    with log.open("xb") as stream:
        try:
            proc = await spawn(
                *argv,
                cwd=repo,
                stdin=subprocess.DEVNULL,
                stdout=stream,
                stderr=stream,
                env={**agent_environment(), "PYTHONUNBUFFERED": "1"},
            )
        except OSError as exc:
            error = str(exc)
            stream.write((error + "\n").encode(errors="replace"))
        else:
            try:
                code = await asyncio.wait_for(proc.wait(), timeout=600)
            except TimeoutError:
                timed_out = True
            finally:
                stop_group(proc)
                await proc.wait()
    return dict(
        argv=argv,
        exit_code=code,
        timed_out=timed_out,
        error=error,
        seconds=round(time.monotonic() - started, 2),
        log=str(log),
    )


def capture(folder, report, collect):
    # A missing checkout must not turn cancellation or a provider failure into a Git error.
    primary = sys.exception()
    try:
        progress(folder, report, **collect())
    except Exception as exc:
        if primary is None:
            raise
        report["review_error"] = str(exc)


def check_checkout(tree, expected, base):
    branch = current_branch(tree)
    if branch != expected:
        raise ValueError(
            f"Expected branch {expected}, found {branch or 'detached HEAD'}. Inspect the worktree manually."
        )
    if revision(tree) != base:
        raise ValueError(
            "Worktree HEAD changed from the starting commit. Inspect the worktree manually."
        )


def worker_prompt(report, assignment):
    title = report.get("title")
    if report["agent"] == "copilot":
        inspection = (
            "Use the built-in file tools (including apply_patch or edit) in this checkout. "
            "Relay runs the supplied tests after your turn. Leave all execution to Relay."
        )
    elif report["agent"] == "codex":
        inspection = (
            "Use read-only shell commands such as ls, rg and cat inside this checkout to find "
            "and read relevant files, including project instructions. Use apply_patch for edits."
        )
    else:
        inspection = (
            "Use built-in file listing, search, read, and edit tools. Reserve the terminal "
            "for the exact test commands below."
        )
    prompt = f"""Implement the assignment in this Git worktree. Read applicable project instructions.
{inspection}
Avoid command wrappers and chaining commands.
Keep edits in this checkout. Do not switch branches, commit, push, deploy, invoke Agentelier,
or contact other agents. Use only the requested local tests, fix issues within scope,
and leave changes here for the calling agent to review. Report changes, tests and open issues.
Respect the original scope. The following JSON provides the assignment, decision and test commands.
"""
    if title:
        prompt = title + "\n" + prompt
    if "failed_tests" in assignment:
        prompt += "The previous edits are in this checkout. Fix the cause of the failed tests (numbered from 1).\n"
        if report["agent"] != "copilot":
            prompt += "Reproduce the failures and rerun the supplied tests.\n"
    return prompt + json.dumps(assignment, ensure_ascii=False)


async def run_attempt(folder, report, prompt, tests):
    from desktop import remember

    agent = report["agent"]
    tree = Path(report["worktree"])
    branch = report["branch"]
    progress(folder, report, stage="editing", tests=[])
    try:
        options = {"title": report.get("title")} if agent == "copilot" else {}
        session, result = await run_agent(agent, tree, prompt, folder, tests, **options)
        progress(folder, report, stage="review", session_id=session, summary=result)
        remember(folder, agent, session)
        if report.get("title") and agent in ("codex", "claude"):
            report["naming"] = await set_title(agent, session, tree, report["title"])
        check_checkout(tree, branch, report["base"])
    finally:
        capture(folder, report, lambda: review(tree, report["base"], folder))

    before = verification_state(tree)
    progress(folder, report, stage="testing")
    try:
        for i, argv in enumerate(tests):
            log = folder / f"test-{i + 1}.log"
            progress(folder, report, current_test=dict(argv=argv, log=str(log)))
            try:
                report["tests"].append(await verify(tree, argv, log))
            finally:
                report.pop("current_test")
            progress(folder, report)
            check_checkout(tree, branch, report["base"])
    finally:
        capture(
            folder,
            report,
            lambda: dict(verification_changed=verification_changes(tree, before)),
        )
    if any(test["exit_code"] != 0 for test in report["tests"]):
        return "tests_failed"
    return "review" if report["changed"] else "no_changes"


def archive_attempt(folder, report, archive):
    from desktop import remember

    archive.mkdir(mode=0o700)

    def move(path):
        path = Path(path)
        return str(path.rename(archive / path.name))

    for name in ("worker.jsonl", "worker.stderr.log"):
        if (folder / name).exists():
            move(folder / name)
    snapshot = dict(
        report,
        status="tests_failed",
        stage="finished",
        tests=[dict(test, log=move(test["log"])) for test in report["tests"]],
        patch=move(report["patch"]),
        patches={key: move(path) for key, path in report["patches"].items()},
    )
    write_json(archive / "report.json", snapshot)
    remember(archive, report["agent"], report["session_id"], run_id=folder.name)


async def work(
    folder, report, task, tests, desktop, decision=None, goal="", max_attempts=1
):
    from desktop import show_worker

    validate_tests(tests)
    validate_goal(goal, max_attempts)
    repo = Path(report["repo"])
    if git(repo, "rev-parse", "--show-prefix").strip():
        raise ValueError("Use the Git repository root.")
    base = revision(repo)
    branch = f"relay/{report['agent']}-{folder.name[:12]}"
    trees = folder.parent / "worktrees"
    trees.mkdir(mode=0o700, exist_ok=True)
    tree = trees / folder.name
    assignment = dict(
        run_id=folder.name,
        task=task,
        decision=decision,
        tests=[shlex.join(argv) for argv in tests],
    )
    if goal:
        assignment.update(goal=goal, max_attempts=max_attempts)
        report.update(goal=goal, max_attempts=max_attempts, attempts=[])
    progress(
        folder, report, stage="checkout", base=base, worktree=str(tree), branch=branch
    )
    git(repo, "worktree", "add", "--no-track", "-b", branch, str(tree), base)

    # Keep only job-wide fields and the shared attempt list if the next worker fails.
    initial = report.copy()
    for attempt in range(1, max_attempts + 1):
        if attempt > 1:
            if (folder / "cancel").exists():
                raise asyncio.CancelledError
            check_checkout(tree, branch, base)
        if goal:
            assignment["attempt"] = report["attempt"] = attempt
        prompt = worker_prompt(report, assignment)
        status = await run_attempt(folder, report, prompt, tests)
        if not goal:
            break
        codes = [test["exit_code"] for test in report["tests"]]
        cancelled = (folder / "cancel").exists()
        retry = (
            status == "tests_failed"
            and attempt < max_attempts
            and not cancelled
            and not report["verification_changed"]
            and all(code is not None and code >= 0 for code in codes)
            and not any(t["timed_out"] or t["error"] for t in report["tests"])
        )
        location = folder / f"attempt-{attempt}" if retry else folder
        report["attempts"].append(
            dict(
                attempt=attempt,
                session_id=report["session_id"],
                exit_codes=codes,
                report=str(location / "report.json"),
                status=status,
            )
        )
        if cancelled:
            raise asyncio.CancelledError
        if not retry:
            break
        assignment["failed_tests"] = [
            dict(test=i, exit_code=code) for i, code in enumerate(codes, 1) if code
        ]
        archive_attempt(folder, report, location)
        report.clear()
        report.update(initial)

    if desktop:
        progress(folder, report, stage="desktop")
        try:
            report["desktop"] = await show_worker(folder, report)
        except (ValueError, OSError, TimeoutError):
            report["desktop"] = {
                "status": "unavailable",
                "error": "Could not open the worker session.",
            }
    return status
