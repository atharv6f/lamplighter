"""Gathers what the service's status says, from the store and from its own state."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from zoneinfo import ZoneInfo

from lamplighter.adapters.telegram import TelegramChannel
from lamplighter.app.health_watch import HealthWatch
from lamplighter.app.heartbeat_watch import HeartbeatWatch
from lamplighter.app.saved_jobs import set_up_jobs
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
    next_jobs,
    results_waiting,
    status_text,
    working_of,
)
from lamplighter.core.link import status_record
from lamplighter.ports import (
    COMMENT_CHANNEL,
    Clock,
    EventLog,
    Failure,
    Inbox,
    JobStore,
    Outbox,
)
from lamplighter.ports.owner_records import Status

NOT_READ = "The status could not be read: {message}"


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
    you did.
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


async def status_of(parts: StatusParts, safe_mode: bool, leaves_mac: bool) -> str:
    """Give the status text as it is now, or say why it could not be read.

    `leaves_mac` says it goes to a channel off this Mac, so it names no
    private job.
    """
    facts = await facts_of(parts, safe_mode, leaves_mac)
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
    facts = await facts_of(parts, safe_mode, leaves_mac=False)
    if isinstance(facts, Failure):
        return facts
    waiting = await results_waiting(parts.outbox, parts.places)
    if isinstance(waiting, Failure):
        return waiting
    record = status_record(facts, reading, results_waiting=waiting, keep_here=keep_here)
    return replace(record, log=log)


async def facts_of(
    parts: StatusParts, safe_mode: bool, leaves_mac: bool
) -> StatusFacts | Failure:
    """Gather what the status says now, or give the store's failure."""
    used = await parts.caps.used()
    if isinstance(used, Failure):
        return used
    working = await _working(parts)
    if isinstance(working, Failure):
        return working
    asking = await _asking(parts)
    if isinstance(asking, Failure):
        return asking
    # Only safe mode keeps messages for later; otherwise a lane takes them.
    kept = await parts.inbox.pending() if safe_mode else ()
    if isinstance(kept, Failure):
        return kept
    jobs = await set_up_jobs(parts.jobs)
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
        leaves_mac=leaves_mac,
        unused_copies=parts.unused_copies,
        paused_since=parts.paused_since,
        # A message you took back is no longer kept: the lanes use it up. What
        # a comment's helper gets is no message of yours.
        kept_messages=sum(
            not row.taken_back and row.inbound.channel != COMMENT_CHANNEL
            for row in kept
        ),
    )


async def _working(parts: StatusParts) -> tuple[Working, ...] | Failure:
    working: list[Working] = []
    for session_id in working_sessions(parts.readies):
        events = await parts.log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        found = working_of(session_id, events)
        if found is not None:
            working.append(found)
    return tuple(working)


async def _asking(parts: StatusParts) -> tuple[Asking, ...] | Failure:
    asking: list[Asking] = []
    for question in parts.questions.for_routing():
        events = await parts.log.read(question.session_id, 0)
        if isinstance(events, Failure):
            return events
        # The question is read from the session that asked, and named by
        # the session you talk to.
        asked = asking_of(question.root, events)
        if asked is not None:
            asking.append(asked)
    return tuple(asking)
