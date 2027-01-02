"""Gives a whole reply back to the model when the run's record says otherwise."""

from collections.abc import Sequence

from lamplighter.core.event_types import REPLY_SENT_BACK
from lamplighter.core.heard import heard_in
from lamplighter.core.next_move import RunCheck
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView
from lamplighter.core.sent_back import (
    OFFER_FROM_NOW_ON,
    SET_UP_CHECK,
    is_only_how_it_went,
    why_sent_back,
)
from lamplighter.core.wish_to_be_told import asks_to_be_told, wish_of
from lamplighter.core.wish_to_last import job_spoken_of, may_mean_once_or_always
from lamplighter.ports import Event, Failure, JsonValue, utc_text


async def send_back(
    session_id: str,
    view: RunView,
    move: RunCheck,
    events: Sequence[Event],
    spec: RunSpec,
    deps: Deps,
) -> bool | Failure:
    """Save `reply_sent_back` if the reply should go back, and say whether it did.

    Saved, the reply leads to nothing and the next move asks the model
    again, with the note under its reply. A kill before the save works out
    the same answer at the next pass, from the same record. `stands` marks a reply
    that nothing is wrong with, so that its words aren't lost if the model, asked to
    write it again, only says that it is done.
    """
    effects = await deps.ledger.effects_of(session_id)
    if isinstance(effects, Failure):
        return effects
    heard = heard_in(events, view, spec, deps.clock.now(), deps.zone())
    wish = wish_of(events)
    to_be_told = _may_use(SET_UP_CHECK, view, spec, deps) and asks_to_be_told(wish)
    offers = _may_use(OFFER_FROM_NOW_ON, view, spec, deps)
    lasts_for = (
        job_spoken_of(events) if offers and may_mean_once_or_always(wish) else None
    )
    note = why_sent_back(
        move.end.text, view, spec, effects, heard, to_be_told, lasts_for
    )
    if note is None:
        return False
    cause = view.last_reply.event_id if view.last_reply is not None else None
    at = utc_text(deps.clock.now())
    told: dict[str, JsonValue] = {"note": note}
    if is_only_how_it_went(note):
        told["stands"] = True
    event = in_run(view, at, REPLY_SENT_BACK, told, cause=cause)
    saved = await deps.log.append(session_id, (event,), view.last_seq)
    return saved if isinstance(saved, Failure) else True


def _may_use(name: str, view: RunView, spec: RunSpec, deps: Deps) -> bool:
    # A job's own run sets nothing up and offers nothing, and neither does a run
    # nobody wrote to.
    return (
        spec.kind == "chat"
        and view.trigger == "message"
        and any(entry.spec.name == name for entry in deps.tools.list_tools())
    )
