"""`undo.apply`: carry out exactly the plan that was shown, with no turn going on."""

from collections.abc import Sequence
from dataclasses import replace
from functools import partial

from lamplighter.app.link.act_runner import Plan, Written
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.undo_lines import undo_line
from lamplighter.app.link.undo_parts import UndoParts
from lamplighter.app.link.undo_plan import refused
from lamplighter.core import (
    UndoDeps,
    UndoPlan,
    plan_hash,
    undo_offered,
    undone_as_planned,
)
from lamplighter.core.link import marked
from lamplighter.core.undo_plan import UndoItem
from lamplighter.ports import EFFECTS_UNDONE, Event, Failure, JsonObject
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal, refusal

NOT_HELD = "That plan is not the one held now. Read the plan again."
CHANGED = "Something in the plan's scope changed since it was shown. Read it again."
CANNOT_PUT_BACK = "The service cannot put files back now."


async def undo_apply(
    context: LinkContext, params: records.UndoApplyParams, client: str
) -> Plan:
    """Give the plan of the act: the undo's own steps, then the act noted.

    The runner holds both lanes for the whole act, as its row says, so the
    plan worked out again here is the one the undo carries out.
    """
    parts = context.own.get(UndoParts)
    write = partial(_undone, parts, params)
    return Plan(Written(write), state="", session_id=params.session)


async def _undone(
    parts: UndoParts, params: records.UndoApplyParams
) -> records.UndoApplyReturns | Refusal | Failure:
    """Carry the shown plan out when it still holds, and say what was put back.

    Nothing is done for a plan no longer held, or one that changed: the
    client reads the plan again. Once the undo is saved, a `Failure` leaves
    it pending, and the session's next undo or turn finishes it.
    """
    shown = parts.shown.find(params.session, params.plan_hash)
    if shown is None:
        return refusal("changed_since_shown", NOT_HELD)
    deps = parts.service()
    if deps is None:
        return refusal("not_ready", CANNOT_PUT_BACK)
    again = await undo_offered(params.session, shown.scope, deps)
    if isinstance(again, Failure):
        # Nothing in the scope to put back any more reads as a change too.
        failed = refused(again)
        if isinstance(failed, Refusal) and failed.reason == "no_such":
            return refusal("changed_since_shown", CHANGED)
        return failed
    if plan_hash(again) != params.plan_hash:
        return refusal("changed_since_shown", CHANGED)
    ended = await undone_as_planned(params.session, again, deps)
    if isinstance(ended, Failure):
        return ended
    return await _outcome(again, params.plan_hash, deps)


async def _outcome(
    plan: UndoPlan, shown: str, deps: UndoDeps
) -> records.UndoApplyReturns | Failure:
    # The undo's own end, `effects_undone`, says what it put back and
    # which actions stopped part way, and why.
    events = await deps.log.read(plan.session_id, 0)
    if isinstance(events, Failure):
        return events
    payload = _undone_payload(events, shown)
    undone = tuple(_ints(payload.get("undone")))
    stopped = _stops(payload.get("stopped"))
    left = tuple(
        _left(item, stopped.get(item.effect_id))
        for item in plan.items
        if item.effect_id not in undone
    )
    return records.UndoApplyReturns(undone=undone, left=left, at_pos=0)


def _undone_payload(events: Sequence[Event], shown: str) -> JsonObject:
    ends = [
        event.payload
        for event in events
        if event.type == EFFECTS_UNDONE and event.payload.get("plan_hash") == shown
    ]
    if not ends:
        raise ValueError("an undo carried out ends with its effects_undone")
    return ends[-1]


def _ints(value: JsonValue | None) -> list[int]:
    if not isinstance(value, list):
        raise ValueError("effects_undone lists the effect ids it put back")
    ids: list[int] = []
    for item in value:
        if type(item) is not int:
            raise ValueError("an effect id is a whole number")
        ids.append(item)
    return ids


def _stops(value: JsonValue | None) -> dict[int, str]:
    # Each action that stopped part way, by its effect id, with why.
    if not isinstance(value, list):
        raise ValueError("effects_undone lists the items that stopped")
    stops: dict[int, str] = {}
    for item in value:
        if not isinstance(item, dict):
            raise ValueError("each stopped item is an object")
        effect_id, why = item.get("effect_id"), item.get("why")
        if type(effect_id) is not int or not isinstance(why, str):
            raise ValueError("a stopped item names its effect and why")
        stops[effect_id] = why
    return stops


def _left(item: UndoItem, stopped: str | None) -> records.UndoLine:
    line = undo_line(item)
    if stopped is None:
        return line
    # A server's answer is outside text; a file's stop is the harness's.
    source = "outside" if item.compensate is not None else "harness"
    return replace(line, reason=marked(stopped, source))
