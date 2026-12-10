"""Finds the copy a coding session works in, before each of its runs."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from lamplighter.core.next_move import is_stop
from lamplighter.ports import (
    RUN_STARTED,
    Event,
    Failure,
    InboxEntry,
    JsonObject,
    Workspace,
    WorkspaceAsk,
    WorkspaceHandle,
    from_stored,
    to_plain,
)


@dataclass(frozen=True, slots=True)
class Busy:
    """The copy is held by `holder`, another session whose run is open."""

    holder: str


@dataclass(frozen=True, slots=True)
class PrepareReview:
    """The session is a review whose pull request is not fetched yet.

    `row` is its first message, whose ask names the pull request and no
    request.
    """

    row: InboxEntry


type SessionCopy = WorkspaceHandle | Busy | PrepareReview | None


async def session_copy(
    session_id: str,
    events: Sequence[Event],
    rows: Sequence[InboxEntry],
    holders: Mapping[str, str],
    workspace: Workspace,
    now: str,
) -> SessionCopy | Failure:
    """Give the copy a session's next run works in, Busy, PrepareReview, or None.

    The copy is the one the session's first run asked for, or for a
    session with no run yet, the one its first message names. A review
    with no run yet gives PrepareReview until the row with its fetched
    pull request is there. It is asked
    for again before each run, so each run gets the handle with the marks
    its record has now, and a discarded copy gives `conflict`. `holders`
    maps a workspace's id to the session whose open run holds it, and a
    copy another session holds is Busy, so two open runs never work in one
    copy. None means no coding session: its runs work in the work folder.
    """
    ask = asked_workspace(events, rows)
    if ask is None:
        return None
    if ask.request is None:
        return _to_prepare(events, rows)
    holder = holders.get(ask.workspace_id, session_id)
    if holder != session_id:
        return Busy(holder)
    return await workspace.create(ask.workspace_id, ask.request, now)


def asked_workspace(
    events: Sequence[Event], rows: Sequence[InboxEntry]
) -> WorkspaceAsk | None:
    """Give the workspace a session works in, from its first run or its rows.

    `rows` are the session's pending rows, oldest first. A stop or a press
    starts no run, so a session's first message names its copy, though a
    stop came before it. A review's first message names only its pull
    request, and the row the harness puts once it is fetched names the
    copy, so that row's ask is given when it is there.
    """
    first_run = next((e for e in events if e.type == RUN_STARTED), None)
    if first_run is not None:
        saved = first_run.payload.get("asked")
        return None if saved is None else from_stored(WorkspaceAsk, saved)
    messages = [row for row in rows if starts_a_run(row)]
    ask = messages[0].inbound.workspace if messages else None
    if ask is None or ask.request is not None:
        return ask
    prepared = (
        row.inbound.workspace
        for row in messages
        if row.inbound.workspace is not None
        and row.inbound.workspace.workspace_id == ask.workspace_id
        and row.inbound.workspace.request is not None
    )
    return next(prepared, ask)


def _to_prepare(events: Sequence[Event], rows: Sequence[InboxEntry]) -> PrepareReview:
    # Only a review's first message asks with no request, and a run keeps
    # only a request: a review's start comes before its first run.
    if any(event.type == RUN_STARTED for event in events):
        raise ValueError("a run started before its review's copy was asked for")
    return PrepareReview(next(row for row in rows if starts_a_run(row)))


def review_stopped(rows: Sequence[InboxEntry]) -> bool:
    """Say whether a stop follows a review's first message in the rows.

    For a session with no run started yet: a stop sent after a review's
    first message, while its pull request is fetched or waits to be
    fetched again, comes before any run that stop could end, so it ends
    the review itself. A stop before that message is not the review's.
    """
    first = next((i for i, row in enumerate(rows) if starts_a_run(row)), None)
    if first is None:
        return False
    ask = rows[first].inbound.workspace
    if ask is None or ask.request is not None:
        return False
    return any(is_stop(row.inbound) for row in rows[first + 1 :])


def kept_handle(handle: WorkspaceHandle) -> JsonObject:
    """Give what a run's events keep of its copy's handle.

    The frozen set is left out: it may hold `MOST_FROZEN` paths, each up
    to `MOST_PATH_BYTES` long, which would make every run's first event
    too large to save. The run's config id holds it, hashed.
    """
    kept = to_plain(handle)
    assert isinstance(kept, dict)
    del kept["frozen"]
    return kept


def starts_a_run(row: InboxEntry) -> bool:
    """Say whether a row starts a run: a message, not a stop or a press."""
    return not is_stop(row.inbound) and row.inbound.kind != "approval_answer"
