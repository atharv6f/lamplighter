"""Pushes a copy's made-up change to a throwaway branch of the public repo.

    uv run python -m scripts.measure.coding_push

It calls no model. A copy of this checkout's `main` gets one made-up file,
is saved, and is pushed through push_branch's own plan and apply to
`lamplighter/<id>` on github.com/atharv6f/lamplighter, with a token of
its own in your Keychain item `lamplighter/github_git`. The
branch is read back and deleted with `gh`. Then a second copy, based on a
local branch whose tip is a made-up commit the remote lacks, is planned
the same way. The local branch is removed after. While both run, the
process list is read every tenth of a second. Every folder it uses lies in
a new folder of your home folder, removed after; this checkout gets only
the throwaway local branch and its commit, for the second copy.

Rule: the branch holds one commit on the copy's base, made by `[code]
author`, which is your git author line, and changing only the made-up
file, and it is gone after. The second plan is refused and names the local
commit; it is never applied. The token is in no process's arguments and in
no plain file left in the measurement's folder (git keeps its objects
compressed, so they are not searched), and the sign-in helper gives it
for https to github.com alone.
"""

import asyncio
import os
import subprocess
import sys
import threading
import uuid
from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters import KeychainSecrets, SystemClock
from lamplighter.adapters.coding_tools.push_branch import (
    Pushing,
    apply_push,
    plan_push,
)
from lamplighter.adapters.git_remote import credential_helper
from lamplighter.adapters.stage import stage_path
from lamplighter.app.code_settings import rules_of_repo
from lamplighter.app.config import Config
from lamplighter.app.main import code_remote, code_workspace, pushing_of
from lamplighter.ports import (
    Failure,
    Plan,
    Secret,
    ToolResult,
    WorkspaceRequest,
    utc_text,
)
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


def helper_answer(protocol: str, host: str) -> str:
    """Give the sign-in helper's answer for `protocol` to `host`, given a made-up token.

    It is the helper's own function, called here as git's request would
    reach it, with a token that is not yours.
    """
    reading, writing = os.pipe()
    os.write(writing, b"made-up-token")
    os.close(writing)
    try:
        request = f"protocol={protocol}\nhost={host}\n"
        return credential_helper.answer("get", request, reading)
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
            # Only a read that worked counts: an empty list proves nothing.
            if listed.returncode == 0:
                self.samples += 1
                held = any(text in listed.stdout for text in self._texts)
                self.seen = self.seen or held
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
    """One copy's try: its base, the plan's or the push's text, and a commit.

    `commit` is the commit pushed, or, for a plan only, the commit the plan
    would push. It is empty when nothing was pushed or planned.
    """

    base: str | None
    text: str
    commit: str


@asynccontextmanager
async def saved_copy(
    config: Config, workspace_id: str, base: str | None
) -> AsyncGenerator[tuple[str | None, Pushing | str]]:
    """Copy `base`, add the made-up file and save; give the base and the push's parts.

    Gives why in place of the parts when the copy was not made or saved.
    The copy is discarded after, whatever happened.
    """
    code = config.code
    assert code is not None, "the settings were written with [code]"
    (repo,) = code.repos
    clock = SystemClock()

    async def token(repo: str) -> Secret | Failure:
        return await asyncio.to_thread(KeychainSecrets().get, TOKEN_NAME)

    remote = code_remote(code, token)

    async def fetched(name: str) -> Mapping[str, str] | Failure:
        got = await remote.fetch_for_copy(name)
        return got if isinstance(got, Failure) else {}

    workspace = code_workspace(config, code, clock, fetched)
    request = WorkspaceRequest(REPO, base, None, "code", None, False, False, None)
    handle = await workspace.create(workspace_id, request, utc_text(clock.now()))
    if isinstance(handle, Failure):
        yield None, f"the copy could not be made: {handle.message}"
        return
    try:
        copy = Path(code.dir) / "copies" / workspace_id
        (copy / MADE_UP_FILE).write_text("A made-up change for a push measurement.\n")
        saved = await workspace.diff(workspace_id, utc_text(clock.now()))
        if isinstance(saved, Failure):
            yield handle.base, f"the copy was not saved: {saved.message}"
            return
        rules = {REPO: rules_of_repo(repo, code)}
        pushing = pushing_of(code, workspace, remote, rules, handle)
        assert pushing is not None, "the settings name a remote and an author"
        yield handle.base, pushing
    finally:
        await workspace.end_processes(workspace_id)
        await workspace.discard(workspace_id)


def plan_text(plan: Plan | ToolResult | Failure) -> str:
    """Give what a plan says: its target, or why it was refused or failed."""
    if isinstance(plan, Failure):
        return plan.message
    return plan.text if isinstance(plan, ToolResult) else f"planned: {plan.target}"


async def push_once(config: Config, workspace_id: str) -> Tried:
    """Push a saved copy of `main` by push_branch's own plan and apply."""
    async with saved_copy(config, workspace_id, None) as (base, pushing):
        if isinstance(pushing, str):
            return Tried(base, pushing, "")
        plan = await plan_push(pushing, pushing.places[0], MESSAGE)
        if not isinstance(plan, Plan) or plan.probe is None:
            return Tried(base, plan_text(plan), "")
        pushed = await apply_push(pushing, pushing.places[0], MESSAGE, plan)
        if isinstance(pushed, Failure):
            return Tried(base, pushed.message, "")
        # Only a push that says it is done made the commit the plan named.
        done = not pushed.is_error
        return Tried(base, pushed.text, str(plan.probe["commit"]) if done else "")


async def plan_once(config: Config, workspace_id: str, base: str) -> Tried:
    """Plan the push of a saved copy of `base`, and never apply it.

    A plan here is the failure this measures, so nothing more is pushed.
    """
    async with saved_copy(config, workspace_id, base) as (copied, pushing):
        if isinstance(pushing, str):
            return Tried(copied, pushing, "")
        plan = await plan_push(pushing, pushing.places[0], MESSAGE)
        if isinstance(plan, Plan) and plan.probe is not None:
            return Tried(copied, plan_text(plan), str(plan.probe["commit"]))
        return Tried(copied, plan_text(plan), "")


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


def remote_tip(branch: str) -> str | None:
    """Give the commit the public repo's `branch` is at, '' for none, None if unknown.

    It is read with no sign-in, as anyone could read it.
    """
    url = f"https://github.com/{GITHUB}.git"
    line = ["git", "ls-remote", "--exit-code", url, f"refs/heads/{branch}"]
    listed = subprocess.run(line, capture_output=True, text=True, check=False)
    # --exit-code gives 2 when the remote has no such branch.
    if listed.returncode == 2:
        return ""
    return listed.stdout.split()[0] if listed.returncode == 0 else None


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
    """Judge the sign-in helper: a sign-in for https to github.com alone."""
    asked = (
        ("https", "github.com"),
        ("http", "github.com"),
        ("https", "gist.github.com"),
        ("https", "example.com"),
        ("https", "github.com.example.com"),
    )
    answers = {f"{p}://{h}": bool(helper_answer(p, h)) for p, h in asked}
    held = answers == {f"{p}://{h}": (p, h) == asked[0] for p, h in asked}
    saw = f"gives a sign-in: {answers}"
    return judged("The sign-in helper", saw, "for https to github.com alone", held)


def deleted(branch: str) -> str:
    """Delete the public repo's `branch` with gh, and say what came of it."""
    line = ["gh", "api", "-X", "DELETE", f"repos/{GITHUB}/git/refs/heads/{branch}"]
    asked = subprocess.run(line, capture_output=True, text=True, check=False)
    tip = remote_tip(branch)
    if tip == "":
        return "gone"
    said = "unknown, as the remote could not be read" if tip is None else "still there"
    return f"{said}; gh exited {asked.returncode}"


def measured(config: Config, root: Path, token: str) -> int:
    """Push once, plan once from the unpushed branch, and judge both and the token."""
    first = f"measure-push-{uuid.uuid4().hex[:8]}"
    branch = f"lamplighter/{first}"
    name, _ = unpushed_branch()
    try:
        try:
            with ProcessWatch((token, "x-access-token:")) as watch:
                pushed = asyncio.run(push_once(config, first))
                refused = asyncio.run(plan_once(config, f"measure-{name[-17:]}", name))
            failed = judged_push(config, branch, pushed)
        finally:
            # Deleted whatever was judged or raised, so no branch stays public.
            outcome = deleted(branch)
    finally:
        git("branch", "-D", name)
    rule = "it is gone after"
    failed += judged(
        "The throwaway branch", f"{branch}: {outcome}", rule, outcome == "gone"
    )
    failed += judged_refusal(refused)
    written = files_holding(root, (token,))
    saw = f"{watch.samples} reads of the process list, token seen: {watch.seen};"
    saw += f" files holding it: {written}"
    rule = "read the process list, and the token is in no process nor file"
    held = watch.samples > 0 and not watch.seen and not written
    return failed + judged("The token", saw, rule, held) + judged_helper()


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
