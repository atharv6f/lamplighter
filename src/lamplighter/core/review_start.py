"""Starts a review: its pull request fetched, its copy made, its first message put."""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, replace

from lamplighter.core.session_copy import PrepareReview
from lamplighter.ports import (
    CheckVerdict,
    Failure,
    Inbound,
    Inbox,
    PullAsk,
    PullHeads,
    RepoRemote,
    Sender,
    Snapshot,
    TestJob,
    TestRules,
    TestRunner,
    Workspace,
    WorkspaceAsk,
    WorkspaceHandle,
    WorkspaceRequest,
    is_python_path,
    review_rules,
    verdict_before_tests,
    verdict_on_tests,
    visible_text,
)

# How much of a commit's id the first message shows, as git shortens one.
COMMIT_CHARS = 12
# The most characters of a review's first message, hidden characters shown,
# so one pull request cannot fill the model's context before the review
# begins. Even at four bytes each, the row stays well under the smallest
# record the inbox may be set to hold.
MOST_TEXT_CHARS = 60_000
CUT_NOTE = "[The diff is cut here. Read the rest in the copy.]"
# Ends the native id of the row a review's start puts, after the first row's.
PREPARED_SUFFIX = "#prepared"
# Who the row a review's start puts comes from: the harness, not you.
HARNESS = Sender(id="harness", verified=True)
NO_COMMAND = "Tests not run: how this repository runs them is not known."
FORK_NOT_RUN = "Tests not run: the branch is a fork's."
NO_GITHUB = "{repo} names no GitHub repository, which a review needs."
MOVED = (
    "The pull request moved, or the test rules changed, while this review"
    " was starting. Start the review again."
)


@dataclass(frozen=True, slots=True)
class ReviewStartParts:
    """What a review calls: its remote, its tests' runner, and its GitHub names.

    `remote` is what its start fetches from, and `runner` runs its tests.
    `github` gives each repository's name as your GitHub connector names
    it, `owner/name`, by the repository's own name, for every repository
    that has one: a review's text names it to read the pull request, so
    a review of a repository with none is refused before its fetch.
    """

    remote: RepoRemote
    runner: TestRunner
    github: Mapping[str, str]


async def prepare_review(
    prepare: PrepareReview,
    workspace: Workspace,
    parts: ReviewStartParts,
    rules: Mapping[str, TestRules],
    inbox: Inbox,
    now: str,
) -> Failure | None:
    """Fetch the pull request, make its copy, and put the row that starts its run.

    The row holds the pull request's diff and, for your own branch, its
    tests' verdict, and asks for the copy at the fetched head. The first
    row stays pending, so the run starts with both, your words first.
    Every step can be done again: a kill before the put does it all once
    more, and the put of a row already there changes nothing. When the
    pull request moved after an earlier try made the copy, the copy no
    longer fits, and `conflict` says to start the review again. A failure
    is given as it is, `invalid_input`, `needs_user` and `conflict` being
    the ones no retry mends. A repository with no GitHub name in
    `parts` is `invalid_input` before anything is fetched.
    """
    ask = prepare.row.inbound.workspace
    if ask is None or ask.review is None:
        raise ValueError("a review's start is asked for a pull request")
    review, workspace_id = ask.review, ask.workspace_id
    # Its run's text names the GitHub repository, so a review of one that
    # has no name stops before any work.
    if review.repo not in parts.github:
        return Failure(
            kind="invalid_input",
            effect="none",
            message=NO_GITHUB.format(repo=review.repo),
            source="settings",
        )
    heads = await parts.remote.fetch_pull(
        review.repo, review.pull, review.base_branch, workspace_id
    )
    if isinstance(heads, Failure):
        return heads
    request = _request(review, heads, prepare.row.inbound.kept_here)
    handle = await _copy(workspace, workspace_id, request, now)
    if isinstance(handle, Failure):
        return handle
    snapshot = await workspace.diff(workspace_id, now)
    if isinstance(snapshot, Failure):
        return snapshot
    tests = await _tests_line(workspace, parts.runner, handle, snapshot, rules)
    if isinstance(tests, Failure):
        return tests
    text = first_text(review, handle.head, handle.base, snapshot, tests)
    row = prepared_row(
        prepare.row.inbound, WorkspaceAsk(workspace_id, request, review), text, now
    )
    accepted = await inbox.accept(row)
    return accepted if isinstance(accepted, Failure) else None


def _request(review: PullAsk, heads: PullHeads, kept_here: bool) -> WorkspaceRequest:
    return WorkspaceRequest(
        repo=review.repo,
        base=heads.merge_base,
        head=heads.head,
        mode="review",
        pull=review.pull,
        kept_here=kept_here,
        head_is_own=heads.head_is_own,
        job=None,
    )


async def _copy(
    workspace: Workspace, workspace_id: str, request: WorkspaceRequest, now: str
) -> WorkspaceHandle | Failure:
    # A copy made by an earlier try, before a kill, holds the head fetched
    # then. When the pull request has moved since, that copy's request is
    # not this one, and an id is never given a second copy: the review is
    # started again, as a new session with a copy of its own.
    handle = await workspace.create(workspace_id, request, now)
    if isinstance(handle, Failure) and handle.kind == "conflict":
        return replace(handle, message=MOVED)
    return handle


async def _tests_line(
    workspace: Workspace,
    runner: TestRunner,
    handle: WorkspaceHandle,
    snapshot: Snapshot,
    rules: Mapping[str, TestRules],
) -> str | Failure:
    # A fork's change is never run, so its tests are not either.
    if not handle.head_is_own:
        return FORK_NOT_RUN
    review = review_rules(rules[handle.repo])
    if not review.command:
        return NO_COMMAND
    verdict = await _verdict(workspace, runner, handle, snapshot, review)
    if isinstance(verdict, Failure):
        return verdict
    first = verdict.evidence[0].text if verdict.evidence else ""
    return f"Tests: {verdict.outcome}. {first}".rstrip()


async def _verdict(
    workspace: Workspace,
    runner: TestRunner,
    handle: WorkspaceHandle,
    snapshot: Snapshot,
    rules: TestRules,
) -> CheckVerdict | Failure:
    # The tests run the head as it is, under review rules, which protect
    # nothing and cap nothing.
    base = await workspace.base_entries(handle.workspace_id)
    if isinstance(base, Failure):
        return base
    before = verdict_before_tests(snapshot, rules, base)
    if before is not None:
        return before
    if snapshot.commit is None:
        raise ValueError("a snapshot without a problem has a commit")
    changed = tuple(
        f.path
        for f in snapshot.files
        if f.status != "deleted" and is_python_path(f.path)
    )
    report = await runner.run(
        TestJob(handle.workspace_id, snapshot.commit, rules, changed)
    )
    if report.ended == "stopped":
        # The runner ended the tests and removed their folder: the cancel goes on.
        raise asyncio.CancelledError
    return verdict_on_tests(snapshot, report, rules, base)


def first_text(
    review: PullAsk, head: str, base: str, snapshot: Snapshot, tests: str
) -> str:
    """Give a review's first message: the pull request, its tests, and its change.

    `head` and `base` are the commits of the head and of where it parted
    from the base branch. Each part is written by someone else, so each
    hidden character in it is shown as its code point. The text is cut at
    `MOST_TEXT_CHARS`, and when the diff was cut, here or by the
    workspace, a note says so.
    """
    head, base = head[:COMMIT_CHARS], base[:COMMIT_CHARS]
    header = (
        f"[Pull request #{review.pull} of {review.repo}, head {head}, parted"
        f" from {review.base_branch} at {base}. Written by someone else.]"
    )
    text = visible_text("\n\n".join((header, tests, _change(snapshot))))
    # Cut once its hidden characters are shown, as each grows to several.
    if len(text) <= MOST_TEXT_CHARS and not snapshot.diff_cut:
        return text
    return f"{text[:MOST_TEXT_CHARS]}\n{CUT_NOTE}"


def _change(snapshot: Snapshot) -> str:
    if snapshot.problem is not None:
        return f"The copy could not be saved: {snapshot.problem}"
    counts = f"+{snapshot.added} -{snapshot.removed}"
    lines = [f"The change: {len(snapshot.files)} files, {counts}."]
    lines += [
        f"Binary: {f.path}, {f.size} bytes." for f in snapshot.files if f.added is None
    ]
    lines.append(snapshot.diff_text)
    return "\n".join(lines)


def prepared_row(
    first: Inbound, ask: WorkspaceAsk | None, text: str, now: str
) -> Inbound:
    """Give the row that follows your first one with a review's first message.

    It has your row's channel and conversation, so the run's replies go
    where you asked and the row joins your session. It is outside, so
    the session is tainted from its first message. `ask` is the copy the
    run works in; a bench trial's run has none.
    """
    return Inbound(
        channel=first.channel,
        native_id=first.native_id + PREPARED_SUFFIX,
        conversation=first.conversation,
        sender=HARNESS,
        kind="message",
        text=text,
        sent_at=now,
        received_at=now,
        outside=True,
        kept_here=first.kept_here,
        workspace=ask,
    )
