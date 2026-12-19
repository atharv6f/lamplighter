"""Holds a call that would send something off this Mac while all work is kept on it."""

from dataclasses import dataclass

from lamplighter.core.approval_step import target_of
from lamplighter.core.event_types import OUTWARD_HELD
from lamplighter.core.next_move import Hold
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView
from lamplighter.ports import Failure, JsonObject, utc_text


@dataclass(frozen=True, slots=True)
class Holding:
    """A run that holds a call while you keep all work on this Mac, and waits.

    `session_id` is the session whose call is held: the run's own, or its
    child's. `wants` names the tool and what it would touch, and `since`
    is when it was first held. `until` is when the hold lapses, for a
    job's run, and None for a run that waits until you switch the hold off
    or send a message. `portable_config_id` is the stored config the run
    is on, so the worker can wake the run when that config is taken out
    of use.
    """

    session_id: str
    wants: str
    since: str
    until: str | None
    portable_config_id: str | None


def wants_text(tool: str, target: str) -> str:
    """Give what a held call wants, as shown: its tool and what it would touch."""
    return f"{tool} {target}"


def held_text(holding: Holding) -> str:
    """Give the line a chat shows for a call it holds."""
    return (
        f"[Held: {holding.wants}. All work is kept on this Mac, so this waits"
        " until you switch that off. A message from you sets it aside.]"
    )


STILL_HELD = "[A call stays held. Carry on this session once it can go on.]"


async def hold(
    session_id: str, view: RunView, move: Hold, spec: RunSpec, deps: Deps
) -> Holding | Failure:
    """Save the call's hold once, as `outward_held`, and give the wait.

    The hold names the call by its reply's seq and its place, as a
    question does, with the tool and what it would touch, so what waits
    can be shown without the model's words. A call held before, let go
    and held again keeps its first hold.
    """
    call = move.call
    target = target_of(call, spec, deps)
    since = call.held_at
    if since is None:
        since = utc_text(deps.clock.now())
        payload: JsonObject = {
            "reply_seq": call.reply_seq,
            "call_index": call.place,
            "call_id": call.call.id,
            "tool": call.call.name,
            "target": target,
        }
        event = in_run(view, since, OUTWARD_HELD, payload, cause=call.reply_id)
        saved = await deps.log.append(session_id, (event,), view.last_seq)
        if isinstance(saved, Failure):
            return saved
    wants = wants_text(call.call.name, target)
    return Holding(session_id, wants, since, move.until, view.portable_config_id)
