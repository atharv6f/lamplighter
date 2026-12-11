"""Pushes a copy's made-up change to a throwaway branch of the public repo.

    uv run python -m scripts.measure.coding_push

It calls no model. A copy of this checkout's `main` gets one made-up file,
is saved, and is pushed through push_branch's own plan and apply to
`lamplighter/<id>` on github.com/atharv6f/lamplighter, with the token
lamplighter reads from your Keychain item `lamplighter/github_git`. The
branch is read back and deleted with `gh`. Then a second copy, based on a
local branch whose tip is a made-up commit the remote lacks, is planned
the same way. The local branch is removed after. While both run, the
process list is read every tenth of a second. Every folder it uses lies in
a new folder of your home folder, removed after; this checkout gets only
the throwaway local branch, for the second copy.

Rule: the branch holds one commit on the copy's base, made by `[code]
author`, which is your git author line, and changing only the made-up
file. The second plan is refused and names the local commit. The token is
in no process's arguments and no file the run wrote, and the sign-in
helper gives it for github.com over https alone.
"""

import asyncio
import os
import subprocess
import sys
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters import KeychainSecrets, SystemClock
from lamplighter.adapters.coding_tools.push_branch import apply_push, plan_push
from lamplighter.adapters.git_remote import credential_helper
from lamplighter.adapters.stage import stage_path
from lamplighter.app.code_settings import rules_of_repo
from lamplighter.app.config import Config
from lamplighter.app.main import code_remote, code_workspace, pushing_of
from lamplighter.ports import Failure, Plan, WorkspaceRequest, utc_text
from scripts.measure.coding_settings import (
    GITHUB,
    REPO,
    checkout_problem,
    coding_settings,
)
from scripts.measure.own_settings import REPO_ROOT
from scripts.measure.verdict import judged

TOKEN_NAME = "github_git"
MADE_UP_FILE = "measure-push.txt"
MESSAGE = "Add a made-up file for a push measurement"
UNPUSHED_SUBJECT = "A made-up local commit for a push measurement"
SAMPLE_S = 0.1


def git(*words: str, cwd: Path = REPO_ROOT) -> str:
    """Run git in `cwd` and give its output, stopping the measurement if it fails."""
    line = ["git", "-C", str(cwd), *words]
    return subprocess.run(
        line, capture_output=True, text=True, check=True
    ).stdout.strip()


def helper_answer(host: str) -> str:
    """Give the sign-in helper's answer for https to `host`, given a made-up token."""
    reading, writing = os.pipe()
    os.write(writing, b"made-up-token")
    os.close(writing)
    try:
        return credential_helper.answer(
            "get", f"protocol=https\nhost={host}\n", reading
        )
    finally:
        os.close(reading)


class ProcessWatch:
    """Reads every process's arguments in a thread, and keeps if any held a text."""

    def __init__(self, texts: tuple[str, ...]) -> None:
        """Watch for `texts`, which are never printed."""
        self._texts, self._stop = texts, threading.Event()
        self.samples, self.seen = 0, False
        self._thread = threading.Thread(target=self._watch, daemon=True)

    def __enter__(self) -> "ProcessWatch":
        """Start reading."""
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        """Stop reading, and wait for the last read."""
        self._stop.set()
        self._thread.join()

    def _watch(self) -> None:
        while not self._stop.is_set():
            line = ["/bin/ps", "-axww", "-o", "args="]
            listed = subprocess.run(line, capture_output=True, text=True, check=False)
            self.samples += 1
            self.seen = self.seen or any(text in listed.stdout for text in self._texts)
            self._stop.wait(SAMPLE_S)


def unpushed_branch() -> tuple[str, str]:
    """Make a local branch at a made-up commit on `main`, and give its name and commit.

    The commit is made with no checkout, from `main`'s own tree, so the
    checkout's files and branch are not touched.
    """
    name = f"measure-unpushed-{uuid.uuid4().hex[:8]}"
    commit = git("commit-tree", "main^{tree}", "-p", "main", "-m", UNPUSHED_SUBJECT)
    git("branch", name, commit)
    return name, commit


@dataclass(frozen=True, slots=True)
class Tried:
    """One copy's push: its base, the plan's or the push's text, the commit planned.

    `commit` is empty when the plan was refused or failed.
    """

    base: str | None
    text: str
    commit: str


async def push_once(config: Config, workspace_id: str, base: str | None) -> Tried:
    """Copy `base`, add the made-up file, save, and push by push_branch's own steps."""
    code = config.code
    assert code is not None, "the settings were written with [code]"
    (repo,) = code.repos
    clock = SystemClock()
    workspace = code_workspace(config, code, clock)
    remote = code_remote(code, KeychainSecrets(), lambda _secret: None)
    request = WorkspaceRequest(REPO, base, None, "code", None, False, False, None)
    handle = await workspace.create(workspace_id, request, utc_text(clock.now()))
    if isinstance(handle, Failure):
        return Tried(None, f"the copy could not be made: {handle.message}", "")
    try:
        copy = Path(code.dir) / "copies" / workspace_id
        (copy / MADE_UP_FILE).write_text("A made-up change for a push measurement.\n")
        saved = await workspace.diff(workspace_id, utc_text(clock.now()))
        if isinstance(saved, Failure):
            return Tried(handle.base, f"the copy was not saved: {saved.message}", "")
        pushing = pushing_of(
            code, workspace, remote, {REPO: rules_of_repo(repo, code)}, handle
        )
        assert pushing is not None, "the settings name a remote and an author"
        plan = await plan_push(pushing, MESSAGE)
        if isinstance(plan, Failure):
            return Tried(handle.base, plan.message, "")
        if not isinstance(plan, Plan):
            return Tried(handle.base, plan.text, "")
        assert plan.probe is not None, "a push's plan holds its probe"
        pushed = await apply_push(pushing, MESSAGE, plan)
        text = pushed.message if isinstance(pushed, Failure) else pushed.text
        return Tried(handle.base, text, str(plan.probe["commit"]))
    finally:
        await workspace.end_processes(workspace_id)
        await workspace.discard(workspace_id)


def commit_lines(config: Config, commit: str) -> tuple[list[str], str, list[str]]:
    """Give the parents, author and changed files of `commit`, from the stage."""
    code = config.code
    assert code is not None, "the settings were written with [code]"
    stage = Path(stage_path(code.dir, REPO))
    shown = git("cat-file", "-p", commit, cwd=stage).splitlines()
    parents = [line.split()[1] for line in shown if line.startswith("parent ")]
    author = next(line for line in shown if line.startswith("author "))
    files = git("diff-tree", "--no-commit-id", "--name-only", "-r", commit, cwd=stage)
    return parents, author, files.splitlines()


def remote_tip(branch: str) -> str:
    """Give the commit the public repo's `branch` is at, read with no sign-in, or ''."""
    line = [
        "git",
        "ls-remote",
        f"https://github.com/{GITHUB}.git",
        f"refs/heads/{branch}",
    ]
    listed = subprocess.run(line, capture_output=True, text=True, check=False).stdout
    return listed.split()[0] if listed.strip() else ""


def files_holding(root: Path, texts: tuple[str, ...]) -> list[str]:
    """Give the files under `root` that hold any of `texts`, which are never printed."""
    found: list[str] = []
    for folder, _, names in os.walk(root):
        for name in names:
            path = Path(folder) / name
            if path.is_symlink():
                continue
            data = path.read_bytes()
            if any(text.encode() in data for text in texts):
                found.append(str(path))
    return found


def judged_push(config: Config, branch: str, pushed: Tried) -> int:
    """Judge the first push: the branch's tip, its commit, the author and the file."""
    code = config.code
    assert code is not None and code.author is not None, "the settings name an author"
    text, commit = pushed.text, pushed.commit
    tip = remote_tip(branch)
    parents, author, files = commit_lines(config, commit) if commit else ([], "", [])
    by_author = author.startswith(f"author {code.author} ")
    held = (
        bool(commit)
        and tip == commit
        and parents == [pushed.base]
        and files == [MADE_UP_FILE]
    )
    saw = f"{text} Tip {tip or 'none'}; parents {parents}; files {files};"
    saw += f" by [code] author: {by_author}"
    rule = "one commit on the base, by [code] author, changing only the made-up file"
    return judged("A push of a copy", saw, rule, held and by_author)


def judged_refusal(refused: Tried) -> int:
    """Judge the second plan: refused, naming the local commit the remote lacks."""
    text = refused.text
    held = refused.commit == "" and UNPUSHED_SUBJECT in text
    rule = "refused, naming the local commit"
    return judged("A push from a base the remote lacks", text, rule, held)


def judged_helper() -> int:
    """Judge the sign-in helper: a sign-in for github.com alone."""
    hosts = ("github.com", "gist.github.com", "example.com", "github.com.example.com")
    answers = {host: bool(helper_answer(host)) for host in hosts}
    held = answers == {host: host == "github.com" for host in hosts}
    return judged(
        "The sign-in helper",
        f"gives a sign-in: {answers}",
        "for github.com alone",
        held,
    )


def deleted(branch: str) -> bool:
    """Delete the public repo's `branch` with gh, and say whether it is gone."""
    line = ["gh", "api", "-X", "DELETE", f"repos/{GITHUB}/git/refs/heads/{branch}"]
    subprocess.run(line, capture_output=True, text=True, check=False)
    return remote_tip(branch) == ""


def measured(config: Config, root: Path, token: str) -> int:
    """Push once, plan once from the unpushed branch, and judge both and the token."""
    first = f"measure-push-{uuid.uuid4().hex[:8]}"
    branch = f"lamplighter/{first}"
    name, _ = unpushed_branch()
    try:
        with ProcessWatch((token, "x-access-token:")) as watch:
            pushed = asyncio.run(push_once(config, first, None))
            refused = asyncio.run(push_once(config, f"measure-{name[-17:]}", name))
        failed = judged_push(config, branch, pushed)
    finally:
        git("branch", "-D", name)
        # Deleted whatever was judged, so no throwaway branch stays public.
        gone = deleted(branch)
    failed += judged("The throwaway branch", f"gone: {gone}", "it is gone after", gone)
    failed += judged_refusal(refused)
    written = files_holding(root, (token,))
    saw = f"{watch.samples} reads of the process list, token seen: {watch.seen};"
    saw += f" files holding it: {written}"
    rule = "in no process's arguments and no file the run wrote"
    failed += judged("The token", saw, rule, not watch.seen and not written)
    return failed + judged_helper()


def main() -> int:
    """Push and plan from copies of this checkout, and judge what happened."""
    problem = checkout_problem()
    if problem is not None:
        print(f"Not measured: {problem}.", file=sys.stderr)
        return 1
    token = KeychainSecrets().get(TOKEN_NAME)
    if isinstance(token, Failure):
        print(f"No token: {token.message}", file=sys.stderr)
        return 1
    name, address = git("config", "user.name"), git("config", "user.email")
    with coding_settings("push", f"{name} <{address}>") as (own, config):
        # The value is read only to look for it where it must not be: in
        # the process list and the files the run wrote. It is never printed.
        return 1 if measured(config, own.root, token.reveal()) else 0


if __name__ == "__main__":
    sys.exit(main())
