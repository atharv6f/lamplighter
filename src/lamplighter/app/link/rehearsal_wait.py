"""The wait of a rehearsal you asked for: until its run ends, and then what it showed.

A rehearsal's brief is saved by its act, in one transaction with the
long work that waits here. The workers carry the rehearsal on as any
session. The work looks at the rehearsal's log until its run ends, and
gives the run as the app shows a run, what it replied and what it did not
do. Your cancel stops the run as /stop does.
"""

import dataclasses

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import built_fold
from lamplighter.app.link.job_rehearsing import JobRehearsing
from lamplighter.app.link.long_work import Progress
from lamplighter.core import REPLY_READY, rehearsal_ended, rehearsal_refused
from lamplighter.core.link import model_reply
from lamplighter.ports import (
    RUN_STARTED,
    Event,
    Failure,
    Inbound,
    owner_wire,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal, refusal

RUNNING = "Rehearsing. Nothing it does reaches the world."
# How often the work looks at the rehearsal's log for its end.
LOOK_S = 1.0


async def rehearsal_shown(
    context: LinkContext,
    rehearsing: JobRehearsing,
    brief: Inbound,
    used_up: str,
    progress: Progress,
) -> JsonValue | Refusal | Failure:
    """Wait for the run that `brief` starts to end, and give what it showed.

    The brief is saved: the workers take it once woken. `used_up` is the
    refusal's text when the brief is used up with no run, as when what it
    rehearses is gone before it starts.
    """
    session_id = brief.conversation
    rehearsing.wake()
    await progress.step(None, None, RUNNING)
    stopped = False
    while True:
        events = await context.log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        if rehearsal_ended(events):
            return await _shown(context, session_id, events)
        gone = await _used_up(context, session_id, events)
        if isinstance(gone, Failure):
            return gone
        if gone:
            return refusal("no_such", used_up)
        if progress.cancel_asked and not stopped:
            stopped = True
            asked = await _stop(context, rehearsing, brief)
            if isinstance(asked, Failure):
                return asked
        await context.clock.sleep(LOOK_S)


async def _used_up(
    context: LinkContext, session_id: str, events: tuple[Event, ...]
) -> bool | Failure:
    # A brief used up with no run: the worker found what it rehearses
    # gone. Its session has started, has no run, and has nothing left in
    # the inbox. The log is read again after the inbox, as a run that
    # started between the two reads took its brief with it.
    if not events or _has_run(events):
        return False
    pending = await context.inbox.pending()
    if isinstance(pending, Failure):
        return pending
    if any(entry.inbound.conversation == session_id for entry in pending):
        return False
    again = await context.log.read(session_id, 0)
    if isinstance(again, Failure):
        return again
    return not _has_run(again)


def _has_run(events: tuple[Event, ...]) -> bool:
    return any(event.type == RUN_STARTED for event in events)


async def _stop(
    context: LinkContext, rehearsing: JobRehearsing, brief: Inbound
) -> Failure | None:
    # The row first and the flag after, as every stop is given. It comes
    # from the brief's own sender, on the brief's channel and session.
    at = utc_text(context.clock.now())
    stop = dataclasses.replace(
        brief,
        native_id=f"{brief.native_id}#stop",
        kind="command",
        text="stop",
        sent_at=at,
        received_at=at,
        command="stop",
    )
    put = await context.inbox.accept(stop)
    if isinstance(put, Failure):
        return put
    rehearsing.stop(stop.conversation)
    return None


async def _shown(
    context: LinkContext, session_id: str, events: tuple[Event, ...]
) -> JsonValue | Failure:
    # What the rehearsal showed: its run as the app shows a run, what it
    # replied, and what it did not do.
    parts = context.feed.parts
    fold = await built_fold(parts.log, parts.outside, session_id, events[-1].pos + 1)
    if isinstance(fold, Failure):
        return fold
    run = fold.run
    if run is None:
        raise ValueError(f"the rehearsal {session_id} ended with no run to show")
    ready = [event for event in events if event.type == REPLY_READY]
    refused, kept_here = rehearsal_refused(events)
    shown = records.Rehearsal(
        session=session_id,
        run=run,
        reply=model_reply(ready[-1]) if ready else None,
        refused=refused,
        saw_nothing=kept_here,
    )
    return owner_wire.to_wire(shown)
