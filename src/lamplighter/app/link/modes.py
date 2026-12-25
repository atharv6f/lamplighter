"""The act `session.set_mode`: you change a session's permission mode.

The change is a `mode_changed` in the session's side log, so a run reads
it at its next call. Each helper the session has at work gets the same
change in its own side log, in the same transaction, so a helper never
keeps power its parent lost. A helper's own mode is not yours to set: it
takes its parent's.
"""

import dataclasses
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from lamplighter.app.link.act_runner import ActRow, Plan, Saved
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import built_fold
from lamplighter.app.link.session_now import session_now
from lamplighter.core import harness_texts, looser, open_helpers
from lamplighter.core.event_types import MODE_CHANGED, READ_VERSION
from lamplighter.core.link import Difference, marked, session_mode
from lamplighter.ports import (
    ActChange,
    Event,
    Failure,
    Hold,
    LogUnchanged,
    NewEvent,
    SideLogEvents,
    utc_text,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    MarkedText,
    PermissionMode,
    SessionSetModeParams,
    SessionSetModeReturns,
)


def mode_event(
    session_id: str,
    was: PermissionMode | None,
    to: PermissionMode,
    client: str,
    at: str,
    *,
    by: Literal["you", "parent"] = "you",
) -> NewEvent:
    """Give the change of a session's mode for its side log. `was` is None at first."""
    payload: JsonObject = {
        "session": session_id,
        "to": to,
        "was": was,
        "by": by,
        "client": client,
    }
    return NewEvent(MODE_CHANGED, READ_VERSION[MODE_CHANGED], payload, at)


@dataclass(frozen=True)
class _Moved:
    # One session whose mode the act may change, as it was read: its mode,
    # whether it read outside text, and the seq its own stream ended at.
    session_id: str
    was: PermissionMode
    read_outside: bool
    seq: int


async def session_set_mode(
    context: LinkContext, params: SessionSetModeParams, client: str
) -> Plan | Refusal | Failure:
    """Plan the change of a session's mode and of each helper's it has at work.

    A session whose message still waits to begin it may have its mode
    changed too: the change is kept for it and wins over the one it starts
    in. Nothing is saved when no session's mode would change.
    """
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    found = await session_now(context, params.session, head)
    if isinstance(found, Failure):
        return found
    if found is None:
        return refusal("no_such", "No session has that id.")
    if found.session.parent is not None:
        return refusal(
            "bad_request", "A helper takes the mode of the session that started it."
        )
    events = await _read_to(context, params.session, head)
    if isinstance(events, Failure):
        return events
    helpers = await _helpers_at_work(context, events, head)
    if isinstance(helpers, Failure):
        return helpers
    own = _Moved(params.session, found.mode, found.session.read_outside, _end(events))
    moved = tuple(one for one in (own, *helpers) if one.was != params.mode)
    session = dataclasses.replace(found.session, mode=params.mode)
    return Plan(
        Saved(
            _change(moved, params, client, context),
            SessionSetModeReturns(session=session, at_pos=0),
            clash=refusal(
                "challenge_gone",
                "The session changed while the change was saved. Ask again.",
            ),
        ),
        state=f"{found.mode}/{found.session.read_outside}",
        differences=tuple(Difference("mode", one.was, params.mode) for one in moved),
        facts={"read_outside": any(one.read_outside for one in moved)},
        statement=_statement(own, moved, params.mode),
        session_id=params.session,
    )


async def _helpers_at_work(
    context: LinkContext, events: Sequence[Event], head: int
) -> list[_Moved] | Failure:
    # Each helper whose call among these events has not ended, and the
    # helpers they have at work in turn. A helper whose first event is not
    # saved yet is passed over: the lane gives it its parent's mode when
    # it starts, and the decision of each call takes the strictest of the
    # helper's and its parents' modes, whichever saved first.
    parts = context.feed.parts
    found: list[_Moved] = []
    for child in open_helpers(events):
        fold = await built_fold(parts.log, parts.outside, child, head + 1)
        if isinstance(fold, Failure):
            return fold
        if fold.session is None:
            continue
        own = await _read_to(context, child, head)
        if isinstance(own, Failure):
            return own
        mode, outside = session_mode(fold), fold.session.read_outside
        found.append(_Moved(child, mode, outside, _end(own)))
        below = await _helpers_at_work(context, own, head)
        if isinstance(below, Failure):
            return below
        found.extend(below)
    return found


async def _read_to(
    context: LinkContext, session_id: str, head: int
) -> tuple[Event, ...] | Failure:
    # The session's own events up to `head`, the place its fold was read at.
    events = await context.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    return tuple(event for event in events if event.pos <= head)


def _end(events: Sequence[Event]) -> int:
    return events[-1].seq if events else 0


def _change(
    moved: tuple[_Moved, ...],
    params: SessionSetModeParams,
    client: str,
    context: LinkContext,
) -> ActChange:
    at = utc_text(context.clock.now())
    logs = tuple(
        SideLogEvents(
            one.session_id,
            (
                mode_event(
                    one.session_id,
                    one.was,
                    params.mode,
                    client,
                    at,
                    by="you" if one.session_id == params.session else "parent",
                ),
            ),
        )
        for one in moved
    )
    return ActChange(side_logs=logs, holds=_holds(moved, params.mode))


def _holds(moved: tuple[_Moved, ...], to: PermissionMode) -> tuple[Hold, ...]:
    # A looser move's level rests on what each session had read when the
    # handler read it, and a run may save outside text before the change
    # is saved. Each changed session's own stream must still end where it
    # was read, or the act is refused and asked again. A tighter move
    # holds nothing: taking power away is safe whatever the run saved,
    # and a busy run must not keep you from it.
    if not any(looser(to, one.was) for one in moved):
        return ()
    return tuple(LogUnchanged(one.session_id, one.seq) for one in moved)


def _statement(
    own: _Moved, moved: tuple[_Moved, ...], to: PermissionMode
) -> tuple[MarkedText, ...]:
    # What a challenge says: the session's own change, and how many
    # helpers change with it.
    lines: list[MarkedText] = []
    if own in moved:
        lines.append(marked(harness_texts.mode_change_asked(own.was, to), "harness"))
    helpers = len(moved) - (own in moved)
    if helpers:
        lines.append(marked(harness_texts.helpers_follow(helpers, to), "harness"))
    return tuple(lines)


ACTS: Mapping[str, ActRow] = {"session.set_mode": ActRow(handler=session_set_mode)}
