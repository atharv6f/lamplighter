"""The `push_branch` tool: one commit of the copy's newest save, pushed to its branch.

The harness saves the copy right before the call, and the question shows
that save, so what you say yes to is what is pushed. The plan writes
nothing but the stage's cache of the remote's branches. It refuses a save
the change's rules refuse, and a base that holds commits the remote does
not have, since git would push those too. It holds the commit it will
push, which apply makes and pushes to `lamplighter/<workspace id>` alone.

A copy of several repositories pushes one of them a call, the one the
arguments name: what the save holds in its folder, on the commit it came
from, to its own remote.
"""

import asyncio
from collections.abc import Awaitable
from dataclasses import dataclass

from lamplighter.ports import (
    Failure,
    JsonObject,
    NotOnRemote,
    PartSave,
    Plan,
    RepoRemote,
    TestRules,
    ToolResult,
    Workspace,
    folders_of,
    verdict_before_tests,
)

PUSH_BRANCH = "push_branch"
PROBE_KIND = "push_branch"
MOST_MESSAGE_CHARS = 2_000
NOTHING_SAVED = "The copy has not been saved yet, so there is nothing to push."
NO_CHANGE = "The copy has no change from its base, so there is nothing to push."
NO_CHANGE_IN = "The folder {folder} has no change, so there is nothing to push."
NOT_PUSHABLE = "This snapshot cannot be pushed: {reason}"
NOT_ON_REMOTE = (
    "The copy's base holds {count} commit(s) the remote does not have, the newest"
    ' "{subject}" by {author}, and a push would send them too, so nothing was'
    " pushed. Ask your owner to push them, or to start a copy from a base the"
    " remote has."
)
SAVED_AGAIN = (
    "The copy was saved again after the question, so nothing was pushed. Call"
    " push_branch again to be asked about the new save."
)
MADE_ANOTHER = (
    "The commit made is not the one you were asked about, so nothing was pushed."
    " Call push_branch again to be asked about the commit it would make now."
)
PUSHED = "Pushed {commit} to {branch} on {remote}."

# Each push at work, by workspace, so a check of it says it cannot tell
# until the push has ended, whichever provider of this process asks.
_AT_WORK: set[str] = set()


@dataclass(frozen=True, slots=True)
class PushPlace:
    """Where one copy's pushes go, and who makes their commit.

    `repo` is the repository pushed, `remote` its remote URL, as the target
    names it, and `base` the copy's base commit. `author` is `Name <address>`.
    """

    repo: str
    remote: str
    workspace_id: str
    base: str
    author: str

    @property
    def branch(self) -> str:
        """Give the remote's branch this copy's pushes replace."""
        return f"lamplighter/{self.workspace_id}"

    def target(self) -> str:
        """Give the target of every push of this copy: the remote and its branch."""
        return f"{self.remote} {self.branch}"


@dataclass(frozen=True, slots=True)
class Pushing:
    """What `push_branch` needs: the copy's saves, its rules, its remotes.

    `copied` names the repository the copy is of, or the several joined,
    and `places` has one place for each of them that has a remote.
    """

    workspace: Workspace
    remote: RepoRemote
    rules: TestRules
    copied: str
    places: tuple[PushPlace, ...]


def push_asked(pushing: Pushing, arguments: JsonObject) -> PushPlace | str:
    """Give where a push with these arguments goes, or what is wrong with them.

    Only a copy with several places has to be told which repository.
    """
    places = {place.repo: place for place in pushing.places}
    wanted, place = {"message"}, pushing.places[0]
    if len(places) > 1:
        wanted, named = {"message", "repository"}, str(arguments.get("repository"))
        if named not in places:
            return f"push_branch needs repository, one of: {', '.join(places)}."
        place = places[named]
    message = arguments.get("message")
    if set(arguments) != wanted or not isinstance(message, str):
        return f"push_branch takes {' and '.join(sorted(wanted))}, each a text."
    if not 1 <= len(message) <= MOST_MESSAGE_CHARS:
        return f"The message must be 1 to {MOST_MESSAGE_CHARS:,} characters."
    return place


async def plan_push(
    pushing: Pushing, place: PushPlace, message: str
) -> Plan | ToolResult | Failure:
    """Plan the push of the newest save, or refuse it.

    The probe holds the save and the commit that apply makes of it, so a
    check reads only whether the branch is at that commit.
    """
    snapshot = await pushing.workspace.newest(place.workspace_id)
    if snapshot is None or isinstance(snapshot, Failure):
        return _refused(NOTHING_SAVED) if snapshot is None else snapshot
    base = await pushing.workspace.base_entries(place.workspace_id)
    if isinstance(base, Failure):
        return base
    failed = verdict_before_tests(snapshot, pushing.rules, base)
    if failed is not None:
        reason = " ".join(item.text for item in failed.evidence)
        return _refused(NOT_PUSHABLE.format(reason=reason))
    # A save with no problem has a commit, as the workspace port says.
    if snapshot.commit is None or not snapshot.files:
        return _refused(NO_CHANGE)
    save = await _save_of(pushing, place, snapshot.commit)
    if isinstance(save, Failure):
        return save
    if save is None:
        folder = folders_of(pushing.copied)[place.repo]
        return _refused(NO_CHANGE_IN.format(folder=folder))
    beyond = await _base_beyond_remote(pushing, place.repo, save.base)
    if beyond is not None:
        return beyond
    commit = await pushing.remote.push_commit(
        place.repo, save.commit, message, place.author
    )
    if isinstance(commit, Failure):
        return commit
    probe: JsonObject = {
        "kind": PROBE_KIND,
        "repo": place.repo,
        "branch": place.branch,
        "snapshot": snapshot.commit,
        "commit": commit,
    }
    return Plan(place.target(), probe, None)


async def apply_push(
    pushing: Pushing, place: PushPlace, message: str, plan: Plan
) -> ToolResult | Failure:
    """Make the planned commit and push it, unless the copy was saved since.

    The work goes on to its end through a cancel, so its result is true:
    a push cut part way could not say whether it reached the remote.
    """
    probe = plan.probe
    if probe is None or not is_own_probe(place, probe):
        return _refused("This plan is for another copy's push, so nothing was pushed.")
    work = _make_and_push(pushing, place, message, probe)
    return await _past_any_cancel(work, place.workspace_id)


async def check_push(pushing: Pushing, probe: JsonObject) -> bool | None:
    """Say whether the remote's branch is at the probe's commit, or None.

    None for another copy's probe, while its push is at work, and when
    the remote cannot be read.
    """
    asked = (place for place in pushing.places if is_own_probe(place, probe))
    place = next(asked, None)
    if place is None or place.workspace_id in _AT_WORK:
        return None
    tips = await pushing.remote.branches(place.repo)
    if isinstance(tips, Failure):
        return None
    return tips.get(place.branch) == probe["commit"]


def is_own_probe(place: PushPlace, probe: JsonObject) -> bool:
    """Say whether a probe is of a push of this copy."""
    return (
        probe.get("kind") == PROBE_KIND
        and probe.get("repo") == place.repo
        and probe.get("branch") == place.branch
        and isinstance(probe.get("snapshot"), str)
        and isinstance(probe.get("commit"), str)
    )


async def _save_of(
    pushing: Pushing, place: PushPlace, snapshot: str
) -> PartSave | None | Failure:
    # A copy of one repository is all of it, on the base it was made at.
    if pushing.copied == place.repo:
        return PartSave(place.base, snapshot)
    return await pushing.remote.part_save(
        pushing.copied, place.repo, place.base, snapshot
    )


async def _base_beyond_remote(
    pushing: Pushing, repo: str, base: str
) -> ToolResult | Failure | None:
    # The cache is fetched first, so the count is against the remote's
    # branches as they are now, and against this remote's alone.
    fetched = await pushing.remote.fetch_branches(repo)
    if isinstance(fetched, Failure):
        return fetched
    beyond = await pushing.remote.not_on_remote(repo, base)
    if beyond is None or isinstance(beyond, Failure):
        return beyond
    return _refused(_not_on_remote_text(beyond))


def _not_on_remote_text(beyond: NotOnRemote) -> str:
    subject, author = _printable(beyond.subject), _printable(beyond.author)
    return NOT_ON_REMOTE.format(count=beyond.count, subject=subject, author=author)


def _printable(text: str) -> str:
    # The subject and author are whatever the base's commit holds, so a
    # control character in them must not reach the model or the screen.
    return "".join(c if c.isprintable() else "?" for c in text)


async def _make_and_push(
    pushing: Pushing, place: PushPlace, message: str, probe: JsonObject
) -> ToolResult | Failure:
    snapshot, planned = str(probe["snapshot"]), str(probe["commit"])
    newest = await pushing.workspace.newest(place.workspace_id)
    if isinstance(newest, Failure):
        return newest
    if newest is None or newest.commit != snapshot:
        return _refused(SAVED_AGAIN)
    save = await _save_of(pushing, place, snapshot)
    if isinstance(save, Failure):
        return save
    if save is None:
        return _refused(MADE_ANOTHER)
    made = await pushing.remote.commit_for_push(
        place.repo, place.workspace_id, save.commit, message, place.author
    )
    if isinstance(made, Failure):
        return made
    if made != planned:
        return _refused(MADE_ANOTHER)
    pushed = await pushing.remote.push(place.repo, made, place.workspace_id)
    if isinstance(pushed, Failure):
        return pushed
    text = PUSHED.format(commit=pushed, branch=place.branch, remote=place.remote)
    return ToolResult(text, False, "done")


async def _past_any_cancel(
    work: Awaitable[ToolResult | Failure], workspace_id: str
) -> ToolResult | Failure:
    _AT_WORK.add(workspace_id)
    task = asyncio.ensure_future(work)
    task.add_done_callback(lambda _: _AT_WORK.discard(workspace_id))
    while True:
        # A cancel waits for the push to end, which git's own time limit
        # bounds, so what the push did is known.
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            continue


def _refused(text: str) -> ToolResult:
    return ToolResult(text, True, "none")
