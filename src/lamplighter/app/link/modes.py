"""The act `session.set_mode`: you change a session's permission mode.

The change is a `mode_changed` in the session's side log, so a run reads
it at its next call. Each helper the session has at work gets the same
change in its own side log, in the same transaction, so a helper never
keeps power its parent lost. A helper's own mode is not yours to set: it
takes its parent's.
"""

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass

from lamplighter.app.link.act_runner import ActRow, Plan, Saved
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import built_fold
from lamplighter.app.link.session_now import session_now
from lamplighter.core import harness_texts, open_helpers
from lamplighter.core.event_types import MODE_CHANGED, READ_VERSION
from lamplighter.core.link import Difference, marked, session_mode
from lamplighter.ports import ActChange, Failure, NewEvent, SideLogEvents, utc_text
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    MarkedText,
    PermissionMode,
    SessionSetModeParams,
    SessionSetModeReturns,
)


@dataclass(frozen=True)
class _Moved:
    # One session whose mode the act changes, as it is before.
    session_id: str
    was: PermissionMode
    read_outside: bool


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
    helpers = await _helpers_at_work(context, params.session, head)
    if isinstance(helpers, Failure):
        return helpers
    own = _Moved(params.session, found.mode, found.session.read_outside)
    moved = tuple(one for one in (own, *helpers) if one.was != params.mode)
    session = dataclasses.replace(found.session, mode=params.mode)
    return Plan(
        Saved(
            _change(moved, params, client, context),
            SessionSetModeReturns(session=session, at_pos=0),
        ),
        state=f"{found.mode}/{found.session.read_outside}",
        differences=tuple(Difference("mode", one.was, params.mode) for one in moved),
        facts={"read_outside": any(one.read_outside for one in moved)},
        statement=_statement(own, moved, params.mode),
        session_id=params.session,
    )


async def _helpers_at_work(
    context: LinkContext, session_id: str, head: int
) -> list[_Moved] | Failure:
    # Each helper whose call in this session has not ended, and the
    # helpers they have at work in turn. A helper whose first event is not
    # saved yet is passed over: the lane gives it its parent's mode when
    # it starts, and the decision of each call takes the strictest of the
    # helper's and its parents' modes, whichever saved first.
    events = await context.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    parts = context.feed.parts
    found: list[_Moved] = []
    for child in open_helpers(tuple(e for e in events if e.pos <= head)):
        fold = await built_fold(parts.log, parts.outside, child, head + 1)
        if isinstance(fold, Failure):
            return fold
        if fold.session is None:
            continue
        found.append(_Moved(child, session_mode(fold), fold.session.read_outside))
        below = await _helpers_at_work(context, child, head)
        if isinstance(below, Failure):
            return below
        found.extend(below)
    return found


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
            (_mode_changed(one, params, client, at),),
        )
        for one in moved
    )
    return ActChange(side_logs=logs)


def _mode_changed(
    one: _Moved, params: SessionSetModeParams, client: str, at: str
) -> NewEvent:
    payload: JsonObject = {
        "session": one.session_id,
        "to": params.mode,
        "was": one.was,
        "by": "you" if one.session_id == params.session else "parent",
        "client": client,
    }
    return NewEvent(MODE_CHANGED, READ_VERSION[MODE_CHANGED], payload, at)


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
        lines.append(marked(harness_texts.helpers_follow(helpers), "harness"))
    return tuple(lines)


ACTS: Mapping[str, ActRow] = {"session.set_mode": ActRow(handler=session_set_mode)}
