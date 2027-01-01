"""Gathers what the service's status says, from the store and from its own state."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from zoneinfo import ZoneInfo

from lamplighter.adapters.telegram import TelegramChannel
from lamplighter.app.health_watch import HealthWatch
from lamplighter.app.heartbeat_watch import HeartbeatWatch
from lamplighter.app.saved_jobs import jobs_with_a_page
from lamplighter.app.worker_lanes import working_sessions
from lamplighter.core import (
    Asking,
    DailyCaps,
    OpenQuestions,
    ReadySessions,
    ReplyPlaces,
    Sender,
    StatusFacts,
    Working,
    asking_of,
    is_look,
    next_jobs,
    results_waiting,
    status_text,
    working_of,
)
from lamplighter.core.conversation_routing import OpenQuestion
from lamplighter.core.link import status_record
from lamplighter.ports import (
    COMMENT_CHANNEL,
    HANDED_CHANNEL,
    Clock,
    Event,
    EventLog,
    Failure,
    Inbox,
    JobStore,
    Outbox,
)
from lamplighter.ports.owner_records import Status

NOT_READ = "The status could not be read: {message}"


class AskedKept:
    """What each open question asks, kept until its session saves something new.

    Questions of a job wait for hours, dozens at once, and the status is told anew at
    each change anywhere. So a session is read whole once, and then only looked at for
    what came after.
    """

    __slots__ = ("_kept",)

    def __init__(self) -> None:
        """Start with nothing read."""
        self._kept: dict[OpenQuestion, tuple[int, Asking | None]] = {}

    async def now(
        self, log: EventLog, questions: Sequence[OpenQuestion]
    ) -> tuple[Asking, ...] | Failure:
        """Give what each of the questions asks, but for one that is closed."""
        kept: dict[OpenQuestion, tuple[int, Asking | None]] = {}
        for question in questions:
            found = await self._of(log, question)
            if isinstance(found, Failure):
                return found
            kept[question] = found
        # A question that is gone is let go with it.
        self._kept = kept
        return tuple(asked for _, asked in kept.values() if asked is not None)

    async def _of(
        self, log: EventLog, question: OpenQuestion
    ) -> tuple[int, Asking | None] | Failure:
        held = self._kept.get(question)
        if held is not None:
            # From the last event it had, so that a session deleted since, which
            # gives nothing at all, isn't taken for one with nothing new.
            tail = await log.read(question.session_id, max(held[0] - 1, 0))
            if isinstance(tail, Failure):
                return tail
            if [event.seq for event in tail] == [held[0]]:
                return held
        events = await log.read(question.session_id, 0)
        if isinstance(events, Failure):
            return events
        # The question is read from the session that asked, and named by
        # the session you talk to.
        last_seq = events[-1].seq if events else 0
        return last_seq, asking_of(question.root, events)


@dataclass(frozen=True)
class StatusParts:
    """What the status reads: the log, the inbox, the day's tally, the service's state.

    `outbox` and `places` say which replies wait on the Mac for a client
    to show them. `telegram` is the Telegram channel, `heartbeat` the ping and `health`
    the watch of the programs beside the service, each None when there is
    none. `jobs` keeps your jobs. `readies` are the
    lanes' queues, the chat lane's first. `unused_copies` counts the ready
    copies no open run held at the start, or None until they are
    counted. `paused_since` is when you paused all work but the chats, if
    you did. `asked` keeps what the open questions ask from one status to the next.
    """

    log: EventLog
    inbox: Inbox
    outbox: Outbox
    places: ReplyPlaces
    clock: Clock
    zone: Callable[[], ZoneInfo]
    caps: DailyCaps
    readies: tuple[ReadySessions, ...]
    questions: OpenQuestions
    sender: Sender
    up_since: datetime
    telegram: TelegramChannel | None
    heartbeat: HeartbeatWatch | None
    health: HealthWatch | None
    jobs: JobStore
    unused_copies: int | None
    paused_since: str | None
    asked: AskedKept


async def status_of(parts: StatusParts, safe_mode: bool) -> str:
    """Give the status text as it is now, or say why it could not be read."""
    facts = await facts_of(parts, safe_mode)
    if isinstance(facts, Failure):
        return NOT_READ.format(message=facts.message)
    return status_text(facts)


async def link_status(
    parts: StatusParts, safe_mode: bool, reading: bool, keep_here: bool, log: str
) -> Status | Failure:
    """Give the status as the owner link's record, or the store's failure.

    `reading` says the lanes are still noting the runs a kill left open,
    `keep_here` that all work is kept on this Mac, and `log` where the
    service writes its log.
    """
    facts = await facts_of(parts, safe_mode)
    if isinstance(facts, Failure):
        return facts
    waiting = await results_waiting(parts.outbox, parts.places)
    if isinstance(waiting, Failure):
        return waiting
    record = status_record(facts, reading, results_waiting=waiting, keep_here=keep_here)
    return replace(record, log=log)


async def facts_of(parts: StatusParts, safe_mode: bool) -> StatusFacts | Failure:
    """Gather what the status says now, or give the store's failure."""
    used = await parts.caps.used()
    if isinstance(used, Failure):
        return used
    working = await _working(parts)
    if isinstance(working, Failure):
        return working
    asking = await parts.asked.now(parts.log, parts.questions.for_routing())
    if isinstance(asking, Failure):
        return asking
    # Only safe mode keeps messages for later; otherwise a lane takes them.
    kept = await parts.inbox.pending() if safe_mode else ()
    if isinstance(kept, Failure):
        return kept
    jobs = await jobs_with_a_page(parts.jobs)
    if isinstance(jobs, Failure):
        return jobs
    caps = parts.caps.caps
    return StatusFacts(
        now=parts.clock.now(),
        zone=parts.zone(),
        safe_mode=safe_mode,
        up_since=parts.up_since,
        working=working,
        asking=asking,
        spent_micro_dollars=used.micro_dollars,
        counted_day=used.day,
        counted_zone=used.zone,
        cap_micro_dollars=caps.micro_dollars,
        runs=used.runs,
        cap_runs=caps.runs,
        unpriced_calls=used.unpriced,
        telegram_set_up=parts.telegram is not None,
        telegram_stopped=parts.sender.stopped.get("telegram"),
        telegram_taken_since=(
            None if parts.telegram is None else parts.telegram.taken_since
        ),
        from_others=0 if parts.telegram is None else parts.telegram.from_others,
        heartbeat_set_up=parts.heartbeat is not None,
        last_ping=None if parts.heartbeat is None else parts.heartbeat.last_ping,
        health=() if parts.health is None else parts.health.states(),
        next_jobs=next_jobs(jobs, parts.clock.now()),
        unused_copies=parts.unused_copies,
        paused_since=parts.paused_since,
        # A message you took back is no longer kept: the lanes use it up. What
        # a comment's helper gets is no message of yours, nor is a handed call.
        kept_messages=sum(
            not row.taken_back
            and row.inbound.channel not in (COMMENT_CHANNEL, HANDED_CHANNEL)
            for row in kept
        ),
    )


async def _working(parts: StatusParts) -> tuple[Working, ...] | Failure:
    working: list[Working] = []
    for session_id in working_sessions(parts.readies):
        events = await parts.log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        found = working_in(session_id, events)
        if found is not None:
            working.append(found)
    return tuple(working)


def working_in(session_id: str, events: Sequence[Event]) -> Working | None:
    """Give what a session works on now, or None for nothing, and for a check's look."""
    return None if is_look(events) else working_of(session_id, events)
