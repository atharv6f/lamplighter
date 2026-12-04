"""Gathers what the service's status says, from the store and from its own state."""

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from lamplighter.adapters.telegram import TelegramChannel
from lamplighter.app.health_watch import HealthWatch
from lamplighter.app.heartbeat_watch import HeartbeatWatch
from lamplighter.app.worker_lanes import working_sessions
from lamplighter.core import (
    Asking,
    DailyCaps,
    JobsReading,
    OpenQuestions,
    ReadySessions,
    Sender,
    StatusFacts,
    Working,
    asking_of,
    next_jobs,
    status_text,
    working_of,
)
from lamplighter.ports import Clock, EventLog, Failure

NOT_READ = "The status could not be read: {message}"


@dataclass(frozen=True)
class StatusParts:
    """What the status reads: the log, the day's tally and the service's state.

    `telegram` is the Telegram channel, `heartbeat` the ping and `health`
    the watch of the programs beside the service, each None when there is
    none. `jobs` is the jobs file as it is read now. `readies` are the
    lanes' queues, the chat lane's first. `unused_copies` counts the ready
    copies no open run held at the start, or None until they are
    counted.
    """

    log: EventLog
    clock: Clock
    zone: ZoneInfo
    caps: DailyCaps
    readies: tuple[ReadySessions, ReadySessions]
    questions: OpenQuestions
    sender: Sender
    up_since: datetime
    telegram: TelegramChannel | None
    heartbeat: HeartbeatWatch | None
    health: HealthWatch | None
    jobs: JobsReading
    unused_copies: int | None


async def status_of(parts: StatusParts, safe_mode: bool, leaves_mac: bool) -> str:
    """Give the status text as it is now, or say why it could not be read.

    `leaves_mac` says it goes to a channel off this Mac, so it names no
    private job.
    """
    used = await parts.caps.used()
    if isinstance(used, Failure):
        return NOT_READ.format(message=used.message)
    working: list[Working] = []
    for session_id in working_sessions(parts.readies):
        events = await parts.log.read(session_id, 0)
        if isinstance(events, Failure):
            return NOT_READ.format(message=events.message)
        found = working_of(session_id, events)
        if found is not None:
            working.append(found)
    asking: list[Asking] = []
    for question in parts.questions.for_routing():
        events = await parts.log.read(question.session_id, 0)
        if isinstance(events, Failure):
            return NOT_READ.format(message=events.message)
        # The question is read from the session that asked, and named by
        # the session you talk to.
        asked = asking_of(question.root, events)
        if asked is not None:
            asking.append(asked)
    cap_micro_dollars, cap_runs = parts.caps.caps
    return status_text(
        StatusFacts(
            now=parts.clock.now(),
            zone=parts.zone,
            safe_mode=safe_mode,
            up_since=parts.up_since,
            working=tuple(working),
            asking=tuple(asking),
            spent_micro_dollars=used[0],
            cap_micro_dollars=cap_micro_dollars,
            runs=used[1],
            cap_runs=cap_runs,
            telegram_set_up=parts.telegram is not None,
            telegram_stopped=parts.sender.stopped.get("telegram"),
            telegram_taken_since=(
                None if parts.telegram is None else parts.telegram.taken_since
            ),
            from_others=0 if parts.telegram is None else parts.telegram.from_others,
            heartbeat_set_up=parts.heartbeat is not None,
            last_ping=None if parts.heartbeat is None else parts.heartbeat.last_ping,
            health=() if parts.health is None else parts.health.states(),
            next_jobs=next_jobs(parts.jobs.in_force, parts.clock.now()),
            jobs_problem=parts.jobs.problem,
            leaves_mac=leaves_mac,
            unused_copies=parts.unused_copies,
        )
    )
