"""`undo.plan`: what an undo would do, worked out with no turn going on."""

from functools import partial

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.quiet_lanes import EveryTurn, QuietLanes
from lamplighter.app.link.undo_lines import plan_record
from lamplighter.app.link.undo_parts import UndoParts
from lamplighter.core import UndoDeps, UndoPlan, UndoScope, plan_hash, undo_planned
from lamplighter.ports import RUN_STARTED, Event, Failure, is_id
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

NO_FOLDER = "The work folder cannot be opened now, so no undo can be worked out."
NO_SESSION = "No session has that id."
NO_RUN = "That session has no run with that id."
NO_RUN_NUMBER = "That session has no run with that number."
RUN_TWICE = "Name the run by its id or by its number, not both."
# Waiting for the chat's own turns is not enough. Every chat and job works in the
# one work folder. An undo checks each file it puts back against the one there
# now, and a command of another chat copies the whole folder for its own undo,
# which would then take this undo's files for the command's.
NO_TURN_BESIDE = EveryTurn(
    "Undo waits until no chat or job is working, since they share one work folder."
)


async def undo_plan(
    context: LinkContext, params: records.UndoPlanParams
) -> records.UndoPlanReturns | Refusal | Failure:
    """Give what undoing the scope would do, without doing any of it.

    The scope is one action when `effect` is named, else every run with
    `all`, else the run named by its id or its number, with every run
    after it for `and_later`, else the newest run. A plan with an action
    to put back is kept as shown, so `undo.apply` can name it by its hash.
    The plan reads the work folder and other runs' effects, which a turn
    may be writing, so it waits for every lane, as `undo.apply` does.
    """
    if not is_id(params.session):
        return refusal("no_such", NO_SESSION)
    events = await context.log.read(params.session, 0)
    if isinstance(events, Failure):
        return events
    if not events:
        return refusal("no_such", NO_SESSION)
    scope = _scope(params, events)
    if isinstance(scope, Refusal):
        return scope
    parts = context.own.get(UndoParts)
    deps = parts.planner()
    if deps is None:
        return refusal("not_ready", NO_FOLDER)
    lanes = context.own.get(QuietLanes)
    return await lanes.held(
        context,
        partial(_planned, context, parts, deps, params.session, scope),
        NO_TURN_BESIDE,
        params.session,
    )


async def _planned(
    context: LinkContext,
    parts: UndoParts,
    deps: UndoDeps,
    session_id: str,
    scope: UndoScope,
) -> records.UndoPlanReturns | Refusal | Failure:
    # Taken first, so a change saved after it comes on the stream.
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    plan = (
        UndoPlan(session_id=session_id, scope=scope, items=())
        if scope.run == 0
        else await undo_planned(session_id, scope, deps)
    )
    if isinstance(plan, Failure):
        return refused(plan)
    will_undo = any(item.heading == "will_undo" for item in plan.items)
    # A plan with nothing to put back has nothing to say yes to.
    shown = parts.shown.keep(plan) if will_undo else plan_hash(plan)
    return records.UndoPlanReturns(plan=plan_record(plan, shown), at_pos=head)


def _scope(
    params: records.UndoPlanParams, events: tuple[Event, ...]
) -> UndoScope | Refusal:
    """Give the scope the params name, with a run numbered from 1 in its session.

    Run 0 is the newest run of a session that has none: nothing to undo.
    A run is named by its id, or by its number as a reply's footer gives
    it, never both.
    """
    if params.run is not None and params.run_number is not None:
        return refusal("bad_request", RUN_TWICE)
    # "Only this one action" wins over the rest, and "everything" over a run.
    if params.effect is not None:
        return UndoScope(run=None, and_later=False, effect_id=params.effect)
    runs = [event.run_id for event in events if event.type == RUN_STARTED]
    if params.all:
        return UndoScope(run=min(1, len(runs)), and_later=True, effect_id=None)
    if params.run_number is not None:
        if not 1 <= params.run_number <= len(runs):
            return refusal("no_such", NO_RUN_NUMBER)
        return UndoScope(
            run=params.run_number, and_later=bool(params.and_later), effect_id=None
        )
    if params.run is None:
        # The newest run, which no run is after.
        return UndoScope(run=len(runs), and_later=False, effect_id=None)
    if params.run not in runs:
        return refusal("no_such", NO_RUN)
    number = runs.index(params.run) + 1
    return UndoScope(run=number, and_later=bool(params.and_later), effect_id=None)


def refused(failure: Failure) -> Refusal | Failure:
    """Give the refusal of a plan the session cannot have now, or a store's failure.

    The plan's own words say why: a session or an effect not there, a run
    or an undo of the session still open, or a work folder too large to
    check.
    """
    match failure.kind:
        case "invalid_input":
            return refusal("no_such", failure.message)
        case "conflict":
            return refusal("run_open", failure.message)
        case "too_large":
            return refusal("too_large", failure.message)
        case _:
            return failure
