"""Tells you what your checks found, each in the chat its check lives in."""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from lamplighter.app.saved_jobs import set_up_jobs
from lamplighter.core.event_types import REPLY_READY
from lamplighter.core.found_run import found_run, in_messages, told_in
from lamplighter.core.progress_text import open_run_id
from lamplighter.core.telling_time import tell_plan
from lamplighter.ports import (
    Clock,
    Event,
    EventLog,
    Failure,
    Finding,
    FindingStore,
    IdSource,
    JobStore,
    Outbound,
    Outbox,
    SavedFinding,
    ScheduledJob,
    out_id_for,
    utc_text,
)

# The newest findings of a check that are read to count those told today.
_MOST_IN_A_DAY = 100

type Work = Callable[[], Awaitable[Failure | None]]


@dataclass(frozen=True)
class FindingTellerParts:
    """What the teller reads and writes.

    `if_idle(work)` does `work` while no chat is carried on, and gives None at once
    without doing it when one is. `zone()` is where you are now. `wake()` has what
    was put in the outbox sent.
    """

    saved: JobStore
    findings: FindingStore
    log: EventLog
    outbox: Outbox
    clock: Clock
    ids: IdSource
    zone: Callable[[], ZoneInfo]
    if_idle: Callable[[Work], Awaitable[Failure | None]]
    wake: Callable[[], None]


class FindingTeller:
    """Moves each finding from the day it was found to its place in the chat.

    Callers can rely on this:

    - `tick` first notes whose time has come, and so what the app may show of them,
      and then puts each of those into its check's chat. One whose chat has a run
      open, or that comes while another chat is carried on, waits for a later tick.
    - A finding stands in its chat once, and its message is in the outbox once,
      however often a kill cuts a tick off.
    - The findings of a check whose chat is not there are left as they are.
    """

    def __init__(self, parts: FindingTellerParts) -> None:
        """Start with nothing read: each tick reads what waits."""
        self._parts = parts

    async def tick(self) -> Failure | None:
        """Tell what is due now."""
        parts = self._parts
        waiting = await parts.findings.waiting()
        if isinstance(waiting, Failure) or not waiting:
            return waiting if isinstance(waiting, Failure) else None
        jobs = await set_up_jobs(parts.saved)
        if isinstance(jobs, Failure):
            return jobs
        checks = {job.id: job for job in jobs if job.watch is not None}
        failed = await self._note_due(waiting, checks)
        if failed is not None:
            return failed
        waiting = await parts.findings.waiting()
        if isinstance(waiting, Failure):
            return waiting
        for job in checks.values():
            due = [s for s in waiting if s.finding.job_id == job.id and s.due_at]
            if due:
                failed = await parts.if_idle(_telling(self._tell, job, due))
                if failed is not None:
                    return failed
        return None

    async def _note_due(
        self, waiting: Sequence[SavedFinding], checks: Mapping[str, ScheduledJob]
    ) -> Failure | None:
        findings, now = self._parts.findings, self._parts.clock.now()
        told: dict[str, Sequence[SavedFinding]] = {}
        for job_id in {saved.finding.job_id for saved in waiting} & checks.keys():
            watch = checks[job_id].watch
            if watch is not None and watch.is_wide:
                newest = await findings.of_job(job_id, _MOST_IN_A_DAY)
                if isinstance(newest, Failure):
                    return newest
                told[job_id] = newest
        plan = tell_plan(waiting, checks, told, now, self._parts.zone())
        at = utc_text(now)
        # Most ticks have none of these, and then nothing is written.
        for ids, counted in ((plan.counted, True), (plan.uncounted, False)):
            failed = await findings.make_due(ids, at, counted) if ids else None
            if failed is not None:
                return failed
        return await findings.drop(plan.dropped, at) if plan.dropped else None

    async def _tell(
        self, job: ScheduledJob, due: Sequence[SavedFinding]
    ) -> Failure | None:
        chat = job.from_chat or ""
        events = await self._parts.log.read(chat, 0)
        if isinstance(events, Failure):
            return events
        # The chat may have been deleted since the jobs were read.
        if not events or open_run_id(events) is not None:
            return None
        already = told_in(events)
        new = [saved for saved in due if saved.finding.id not in already]
        for findings in in_messages(new):
            saved = await self._put_in(chat, job.name or job.id, findings, events)
            if isinstance(saved, Failure):
                return saved
            events = saved
        return await self._sent(chat, due, events)

    async def _put_in(
        self,
        chat: str,
        name: str,
        findings: Sequence[Finding],
        events: Sequence[Event],
    ) -> Sequence[Event] | Failure:
        parts = self._parts
        at = utc_text(parts.clock.now())
        run = found_run(findings, name, events, parts.ids.new_id(), at)
        last = await parts.log.append(chat, run, events[-1].seq)
        if isinstance(last, Failure):
            return last
        return await parts.log.read(chat, 0)

    async def _sent(
        self, chat: str, due: Sequence[SavedFinding], events: Sequence[Event]
    ) -> Failure | None:
        # After a kill this finds what stands in the chat already, and does the rest.
        parts = self._parts
        replies = {e.seq: e for e in events if e.type == REPLY_READY}
        told = told_in(events)
        ids = [saved.finding.id for saved in due if saved.finding.id in told]
        for seq in sorted({told[each] for each in ids}):
            out = Outbound(
                out_id=out_id_for(chat, seq),
                session_id=chat,
                kind="reply",
                text=str(replies[seq].payload["text"]),
            )
            queued = await parts.outbox.enqueue(out)
            if isinstance(queued, Failure):
                return queued
        parts.wake()
        return await parts.findings.mark_told(ids, utc_text(parts.clock.now()))


def _telling(
    tell: Callable[[ScheduledJob, Sequence[SavedFinding]], Awaitable[Failure | None]],
    job: ScheduledJob,
    due: Sequence[SavedFinding],
) -> Work:
    # Made here, so each work keeps the check it was made for.
    return lambda: tell(job, due)
