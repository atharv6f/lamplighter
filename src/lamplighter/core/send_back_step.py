"""Gives a whole reply back to the model when the run's record says otherwise."""

from lamplighter.core.event_types import REPLY_SENT_BACK
from lamplighter.core.next_move import RunCheck
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView
from lamplighter.core.sent_back import why_sent_back
from lamplighter.ports import Failure, utc_text


async def send_back(
    session_id: str, view: RunView, move: RunCheck, spec: RunSpec, deps: Deps
) -> bool | Failure:
    """Save `reply_sent_back` if the reply should go back, and say whether it did.

    Saved, the reply leads to nothing and the next move asks the model
    again, with the note under its reply. A kill before the save works out
    the same answer at the next pass, from the same record.
    """
    effects = await deps.ledger.effects_of(session_id)
    if isinstance(effects, Failure):
        return effects
    note = why_sent_back(move.end.text, view, spec, effects)
    if note is None:
        return False
    cause = view.last_reply.event_id if view.last_reply is not None else None
    at = utc_text(deps.clock.now())
    event = in_run(view, at, REPLY_SENT_BACK, {"note": note}, cause=cause)
    saved = await deps.log.append(session_id, (event,), view.last_seq)
    return saved if isinstance(saved, Failure) else True
