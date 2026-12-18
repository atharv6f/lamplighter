"""Runs a job's wake test before its run, and saves what it found: `wake_checked`.

The test is a script, or the pages whose change wakes the job.

The event is saved outside any run, and the model never sees it. When the
test found nothing new, the event carries the id of the job's message, so
it uses the message up: the next pass marks the row routed, and no run
starts. Any other answer lets the next pass start the run.
"""

from lamplighter.core.event_types import READ_VERSION
from lamplighter.core.next_move import WakeTest
from lamplighter.core.routing import session_started
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_spec import RunSpec, WakePages
from lamplighter.core.run_view import RunView
from lamplighter.core.starting_mode import starting_mode
from lamplighter.core.wake_pages import check_pages
from lamplighter.ports import (
    WAKE_CHECKED,
    Failure,
    JsonObject,
    NewEvent,
    WakeAnswer,
    inbound_event_id,
    utc_text,
)


async def wake_test(
    session_id: str, view: RunView, move: WakeTest, spec: RunSpec, deps: Deps
) -> Failure | None:
    """Run the wake test, then save its answer, with the session's start if new.

    A kill before the answer is saved runs the test again at the next
    pass, since nothing of it stands yet. Once it is saved the test is
    never run again for the message. A cancelled turn saves nothing, as
    the check, or the race of the page fetches, lets the cancellation
    through.
    """
    inbound = move.row.inbound
    # A job's message is named by its occurrence's key: the job's id, an
    # at sign, and when it was due.
    job_id = inbound.native_id.partition("@")[0]
    found = await _tested(session_id, move, job_id, spec, deps)
    if isinstance(found, Failure):
        return found
    answer, test = found
    row_event = inbound_event_id(inbound.channel, inbound.native_id)
    at = utc_text(deps.clock.now())
    checked = NewEvent(
        type=WAKE_CHECKED,
        v=READ_VERSION[WAKE_CHECKED],
        payload={
            "row_event": row_event,
            "result": answer.result,
            "evidence": answer.evidence,
            **test,
        },
        at=at,
        event_id=row_event if answer.result == "nothing_new" else None,
    )
    if view.session_exists:
        batch = [checked]
    else:
        # The look can start the session, before its run: the session
        # starts in its job's mode here, as a run would start it.
        mode = await starting_mode(inbound, deps)
        if isinstance(mode, Failure):
            return mode
        batch = [session_started(inbound, at, mode), checked]
    saved = await deps.log.append(session_id, batch, view.last_seq)
    return saved if isinstance(saved, Failure) else None


async def _tested(
    session_id: str, move: WakeTest, job_id: str, spec: RunSpec, deps: Deps
) -> tuple[WakeAnswer, JsonObject] | Failure:
    # The answer, and what the event saves of the test that gave it: the
    # script's name and hash, or each page with the hash of its text.
    test = move.test
    if isinstance(test, WakePages):
        bound_s = spec.cancel_bound_ms / 1000
        checked = await check_pages(session_id, test, job_id, bound_s, deps)
        if isinstance(checked, Failure):
            return checked
        return checked.answer, {"pages": checked.saved()}
    if deps.check is None:
        # Only a job's spec names a wake test, and every caller that can
        # carry a job's session on gives a check.
        raise ValueError(f"no check runs the wake test {test.name} for this caller")
    answer = await deps.check.wake(test, job_id, move.row.inbound.sent_at)
    return answer, {"test": {"name": test.name, "hash": test.hash}}
