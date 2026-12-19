"""A rehearsal of a job you ask for over the owner link: one run that changes nothing.

The act saves the rehearsal's brief in the inbox with its long work, in
one transaction. The workers carry the rehearsal on as any session: its
run takes the config in use, and the policy skips every change and every
outward action, outward reads too. The work waits for the run's end and
gives what it showed. No ledger row is written: a rehearsal is not a run
of the job.
"""

import dataclasses
from collections.abc import Mapping

from lamplighter.app.check_hashes import check_hashes, file_bytes
from lamplighter.app.link.act_runner import ActRow, Plan, Started
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import built_fold
from lamplighter.app.link.job_rehearsing import JobRehearsing
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.long_work import Progress
from lamplighter.core import (
    facts_of,
    owner_rehearsal_inbound,
    rehearsal_ended,
    rehearsal_refused,
)
from lamplighter.ports import (
    RUN_STARTED,
    ActChange,
    Event,
    Failure,
    OccurrenceRow,
    ScheduledJob,
    owner_wire,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import JobRehearseParams

NO_SUCH_JOB = "No job in force has that id."
CAP_REACHED = (
    "Half of today's spend cap is used, and a rehearsal never takes the money"
    " of today's real runs. Try again tomorrow, or raise the cap."
)
LOCAL_MODEL_DOWN = (
    "This job is private, so its rehearsal runs only on a model of this Mac,"
    " and none is up."
)
JOB_GONE = "The job left the jobs in force before its rehearsal started."
RUNNING = "Rehearsing the job. Nothing it does reaches the world."
# How often the work looks at the rehearsal's log for its end.
LOOK_S = 1.0


async def job_rehearse(
    context: LinkContext, params: JobRehearseParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a rehearsal of the job in force, on the config in use.

    It is refused with `cap_reached` once half the day's dollars are spent,
    since a rehearsal ends there, and with `local_model_down` for a private
    job when no model of this Mac is up.
    """
    parts = context.own.get(JobsParts)
    rehearsing = context.own.get(JobRehearsing)
    in_force = parts.reading().in_force
    jobs = in_force.jobs if in_force is not None else ()
    job = next((one for one in jobs if one.id == params.job), None)
    if in_force is None or job is None:
        return refusal("no_such", NO_SUCH_JOB)
    cannot = await _cannot_run(rehearsing, job)
    if cannot is not None:
        return cannot
    second = context.clock.now().replace(microsecond=0)
    hashes = check_hashes(parts.folder, in_force, file_bytes)
    row = facts_of(job, in_force, hashes, second).rehearsed(second)
    brief = owner_rehearsal_inbound(row)

    async def work(progress: Progress) -> JsonValue | Refusal | Failure:
        return await _rehearsed(context, rehearsing, row, progress)

    return Plan(Started(work, ActChange(accept=(brief,))), state=row.key)


async def _cannot_run(
    rehearsing: JobRehearsing, job: ScheduledJob
) -> Refusal | Failure | None:
    # Why a rehearsal would end before its first step, if it would.
    reached = await rehearsing.caps()
    if isinstance(reached, Failure):
        return reached
    if reached.half_spent or reached.micro_dollars is not None:
        return refusal("cap_reached", CAP_REACHED)
    if not job.private:
        return None
    checks = await rehearsing.local_models()
    if checks is None or isinstance(checks, Failure):
        # No config is in use, or its models could not be read, so no
        # model of this Mac is known to be up.
        return refusal("local_model_down", LOCAL_MODEL_DOWN)
    for check in checks.values():
        if await check.health() is None:
            return None
    return refusal("local_model_down", LOCAL_MODEL_DOWN)


async def _rehearsed(
    context: LinkContext,
    rehearsing: JobRehearsing,
    row: OccurrenceRow,
    progress: Progress,
) -> JsonValue | Refusal | Failure:
    # The brief is saved: the workers take it once woken, and the work
    # waits for the run's end. Your cancel stops the run as /stop does.
    session_id = row.session_id or ""
    rehearsing.wake()
    await progress.step(None, None, RUNNING)
    stopped = False
    while True:
        events = await context.log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        if rehearsal_ended(events):
            return await _shown(context, session_id, events)
        used_up = await _used_up(context, session_id, events)
        if isinstance(used_up, Failure):
            return used_up
        if used_up:
            return refusal("no_such", JOB_GONE)
        if progress.cancel_asked and not stopped:
            stopped = True
            asked = await _stop(context, rehearsing, row)
            if isinstance(asked, Failure):
                return asked
        await context.clock.sleep(LOOK_S)


async def _used_up(
    context: LinkContext, session_id: str, events: tuple[Event, ...]
) -> bool | Failure:
    # A brief used up with no run: the worker found the job gone. Its
    # session has started, has no run, and has nothing left in the inbox.
    # The log is read again after the inbox, as a run that started between
    # the two reads took its brief with it.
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
    context: LinkContext, rehearsing: JobRehearsing, row: OccurrenceRow
) -> Failure | None:
    # The row first and the flag after, as every stop is given. It comes
    # from the brief's own sender, on the brief's channel and session.
    at = utc_text(context.clock.now())
    stop = dataclasses.replace(
        owner_rehearsal_inbound(row),
        native_id=f"{row.key}#stop",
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
    # What the rehearsal showed: its run as the app shows a run, and what
    # it did not do.
    parts = context.feed.parts
    fold = await built_fold(parts.log, parts.outside, session_id, events[-1].pos + 1)
    if isinstance(fold, Failure):
        return fold
    run = fold.run
    if run is None:
        raise ValueError(f"the rehearsal {session_id} ended with no run to show")
    refused, read_off = rehearsal_refused(events)
    shown = records.Rehearsal(
        session=session_id, run=run, refused=refused, saw_nothing=read_off
    )
    return owner_wire.to_wire(shown)


ACTS: Mapping[str, ActRow] = {"job.rehearse": ActRow(handler=job_rehearse)}
