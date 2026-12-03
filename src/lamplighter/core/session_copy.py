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


type SessionCopy = WorkspaceHandle | Busy | None


async def session_copy(
    session_id: str,
    events: Sequence[Event],
    rows: Sequence[InboxEntry],
    holders: Mapping[str, str],
    workspace: Workspace,
    now: str,
) -> SessionCopy | Failure:
    """Give the copy a session's next run works in, Busy, or None.

    The copy is the one the session's first run asked for, or for a
    session with no run yet, the one its first message names. It is asked
    for again before each run, so each run gets the handle with the marks
    its record has now, and a discarded copy gives `conflict`. `holders`
    maps a workspace's id to the session whose open run holds it, and a
    copy another session holds is Busy, so two open runs never work in one
    copy. None means no coding session: its runs work in the work folder.
    """
    ask = asked_workspace(events, rows)
    if ask is None:
        return None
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
    stop came before it.
    """
    first_run = next((e for e in events if e.type == RUN_STARTED), None)
    if first_run is not None:
        saved = first_run.payload.get("asked")
        return None if saved is None else from_stored(WorkspaceAsk, saved)
    message = next((r for r in rows if starts_a_run(r)), None)
    return None if message is None else message.inbound.workspace


def kept_handle(handle: WorkspaceHandle) -> JsonObject:
    """Give what a run's events keep of its copy's handle.

    The frozen set is left out: it may hold 20,000 paths, which would make
    every run's first event too large to save. The run's config id holds
    it, hashed.
    """
    kept = to_plain(handle)
    assert isinstance(kept, dict)
    del kept["frozen"]
    return kept


def starts_a_run(row: InboxEntry) -> bool:
    """Say whether a row starts a run: a message, not a stop or a press."""
    return not is_stop(row.inbound) and row.inbound.kind != "approval_answer"
