"""Runs a job's wake test before its run, and saves what it found: `wake_checked`.

The event is saved outside any run, and the model never sees it. When the
test found nothing new, the event carries the id of the job's message, so
it uses the message up: the next pass marks the row routed, and no run
starts. Any other answer lets the next pass start the run.
"""

from lamplighter.core.event_types import READ_VERSION
from lamplighter.core.next_move import WakeTest
from lamplighter.core.routing import session_started
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_view import RunView
from lamplighter.ports import (
    WAKE_CHECKED,
    Failure,
    NewEvent,
    inbound_event_id,
    utc_text,
)


async def wake_test(
    session_id: str, view: RunView, move: WakeTest, deps: Deps
) -> Failure | None:
    """Run the wake test, then save its answer, with the session's start if new.

    A kill before the answer is saved runs the test again at the next
    pass, since nothing of it stands yet. Once it is saved the test is
    never run again for the message. A cancelled turn saves nothing, as
    the check lets the cancellation through.
    """
    if deps.check is None:
        # Only a job's spec names a wake test, and every caller that can
        # carry a job's session on gives a check.
        raise ValueError(f"no check runs the wake test {move.ref.name} for this caller")
    inbound = move.row.inbound
    # A job's message is named by its occurrence's key: the job's id, an
    # at sign, and when it was due.
    job_id = inbound.native_id.partition("@")[0]
    answer = await deps.check.wake(move.ref, job_id, inbound.sent_at)
    row_event = inbound_event_id(inbound.channel, inbound.native_id)
    at = utc_text(deps.clock.now())
    checked = NewEvent(
        type=WAKE_CHECKED,
        v=READ_VERSION[WAKE_CHECKED],
        payload={
            "row_event": row_event,
            "result": answer.result,
            "evidence": answer.evidence,
            "test": {"name": move.ref.name, "hash": move.ref.hash},
        },
        at=at,
        event_id=row_event if answer.result == "nothing_new" else None,
    )
    batch = (
        [checked] if view.session_exists else [session_started(inbound, at), checked]
    )
    saved = await deps.log.append(session_id, batch, view.last_seq)
    return saved if isinstance(saved, Failure) else None
