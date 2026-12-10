"""Sets up a bench trial of a review task: its pull request, first message and spec.

A review task's made-up GitHub, `connectors/github.json`, holds one pull
request: its title, its text, its commits and its diff. Its trial runs
as a review of that pull request does, with the trial's container
holding the head in place of a copy: the run reads the review text, is
offered only a review's tools, sees what it reads with its hidden
characters shown, and starts from the message a review's start puts
after your own, built from that data with no fetch. It keeps the
chat's limits, and no tests run before it.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.app.only_tools import OnlyTools
from lamplighter.bench import ReviewSession
from lamplighter.core import (
    FORK_NOT_RUN,
    RunSpec,
    first_text,
    review_tools,
    trial_review_spec,
)
from lamplighter.ports import ChangedFile, ChangeStatus, PullAsk, Snapshot, ToolProvider

# The line a review of your own branch shows for tests that did not run,
# as a review's start writes a verdict's outcome and first line.
TESTS_NOT_RUN = "Tests: unknown. The tests did not run."
_PULL_KEY = re.compile(r"get/(?P<owner>[^/]+)/(?P<repo>[^/]+)/(?P<pull>[1-9][0-9]*)")
_BY = ["method", "owner", "repo", "pullNumber"]
_FILE_START = re.compile(r"(?m)^(?=diff --git )")


@dataclass(frozen=True)
class TrialPull:
    """The one pull request a review task's made-up GitHub holds.

    `ask` names it by its repository's name, its number and its base
    branch; `github` is the repository as `owner/name`. `head` is the
    commit of its head, and `base` the commit where the head parted from
    the base branch: a task's data gives it as the base's `sha`. `change`
    is what its diff shows, as a save of a copy gives it.
    """

    ask: PullAsk
    github: str
    head: str
    base: str
    change: Snapshot


@dataclass(frozen=True)
class ReviewTrial:
    """A review trial's spec and tools, and the message the harness puts first."""

    spec: RunSpec
    tools: ToolProvider
    opening: str


def trial_pull(task_folder: Path) -> TrialPull | str:
    """Read the pull request of the task's made-up GitHub, or say why it cannot be.

    The pull request is the one `pull_request_read` answer of the `get`
    method; its diff is the answer of `get_diff` for the same one.
    """
    try:
        data = json.loads((task_folder / "connectors" / "github.json").read_bytes())
        table = data["reads"]["pull_request_read"]
        answers, by = table["answers"], table.get("by")
    except (OSError, ValueError, KeyError, TypeError) as error:
        return f"The task's made-up GitHub has no pull request to review: {error!r}"
    if not isinstance(answers, dict):
        return "The task's made-up GitHub's pull request answers are not a table."
    if by != _BY:
        # The server keys each answer by these arguments, in this order.
        return f"The task's made-up GitHub must key pull requests by {_BY}."
    table = cast(dict[str, object], answers)
    found = [match for key in table if (match := _PULL_KEY.fullmatch(key))]
    if len(found) != 1:
        return "The task's made-up GitHub must hold exactly one pull request."
    match = found[0]
    named = f"{match['owner']}/{match['repo']}/{match['pull']}"
    return _pull_of(match, table[match.group(0)], table.get(f"get_diff/{named}"))


def review_trial(
    spec: RunSpec, tools: ToolProvider, session: ReviewSession, pull: TrialPull
) -> ReviewTrial:
    """Give the run's spec, its built-in tools, and the review's first message.

    `tools` are the trial's built-in tools, before its made-up servers,
    and only the reads a review lists are kept of them. The servers'
    tools are offered beside them as the spec's narrowed grant allows. A
    trial runs no tests before its review, so the tests' line of your
    own branch says they did not run.
    """
    own = session.head_is_own
    tests = TESTS_NOT_RUN if own else FORK_NOT_RUN
    return ReviewTrial(
        trial_review_spec(spec, pull.ask, pull.github, own),
        OnlyTools(tools, review_tools(own)),
        first_text(pull.ask, pull.head, pull.base, pull.change, tests),
    )


def diff_snapshot(diff: str) -> Snapshot | str:
    """Give the change a pull request's diff shows, or say why it cannot.

    Each file's lines are those its hunks add and remove. A diff that
    does not start with a file is refused, and so is one of a binary
    file, since a review's first message names a binary's size, which a
    diff does not show, or of a rename, since a copy's save shows two
    files where the rename shows one. The save has no commit of its own.
    """
    if not diff.startswith("diff --git "):
        return "The pull request's diff must start with `diff --git`."
    files = tuple(_changed(part) for part in _FILE_START.split(diff) if part)
    if any(f.added is None for f in files):
        return "The pull request's diff must change no binary file."
    if re.search(r"(?m)^(rename|copy) from ", diff):
        # A copy's save shows a rename as a delete and an add.
        return "The pull request's diff must show a rename as a delete and an add."
    return Snapshot(
        commit=None,
        tree=None,
        files=files,
        added=sum(f.added or 0 for f in files),
        removed=sum(f.removed or 0 for f in files),
        diff_text=diff,
        diff_cut=False,
        problem=None,
        not_plain_python=(),
    )


def _pull_of(match: re.Match[str], pull: object, diff: object) -> TrialPull | str:
    head, base = _field(pull, "head", "sha"), _field(pull, "base", "sha")
    branch = _field(pull, "base", "ref")
    if head is None or base is None or branch is None:
        return "The pull request's head and base need their sha, and the base its ref."
    if not isinstance(diff, dict) or not isinstance(
        text := cast(dict[str, object], diff).get("diff"), str
    ):
        return "The task's made-up GitHub has no diff of its pull request."
    change = diff_snapshot(text)
    if isinstance(change, str):
        return change
    owner, repo = match["owner"], match["repo"]
    ask = PullAsk(repo=repo, pull=int(match["pull"]), base_branch=branch)
    return TrialPull(ask, f"{owner}/{repo}", head, base, change)


def _field(pull: object, side: str, key: str) -> str | None:
    if not isinstance(pull, dict):
        return None
    part = cast(dict[str, object], pull).get(side)
    if not isinstance(part, dict):
        return None
    value = cast(dict[str, object], part).get(key)
    return value if isinstance(value, str) and value else None


def _changed(part: str) -> ChangedFile:
    # The lines before a file's first hunk are its header; in a hunk, lines
    # that start with `-` and `+` are lines removed and added, whatever
    # follows.
    header, _, hunks = part.partition("\n@@")
    path = _git_path(header)
    if "\nBinary files " in f"\n{header}" or "\nGIT binary patch" in header:
        return ChangedFile(path, _status(header), None, None, 0)
    lines = hunks.split("\n")[1:]
    added = sum(1 for line in lines if line.startswith("+"))
    removed = sum(1 for line in lines if line.startswith("-"))
    return ChangedFile(path, _status(header), added, removed, 0)


def _status(header: str) -> ChangeStatus:
    if "\nnew file mode" in header:
        return "added"
    if "\ndeleted file mode" in header:
        return "deleted"
    return "modified"


def _git_path(header: str) -> str:
    # `diff --git a/<path> b/<path>`: the path the file has after the change,
    # or had before a delete. A task's own diff names no path with ` b/` in it.
    return header.split("\n", 1)[0].rsplit(" b/", 1)[-1]
