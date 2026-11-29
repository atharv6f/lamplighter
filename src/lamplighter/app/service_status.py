"""Gathers what the service's status says, from the store and from its own state."""

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from lamplighter.core import (
    Asking,
    DailyCaps,
    OpenQuestions,
    ReadySessions,
    Sender,
    StatusFacts,
    asking_of,
    status_text,
    working_of,
)
from lamplighter.ports import Clock, EventLog, Failure

NOT_READ = "The status could not be read: {message}"


@dataclass(frozen=True)
class StatusParts:
    """What the status reads: the log, the day's tally and the service's state."""

    log: EventLog
    clock: Clock
    zone: ZoneInfo
    caps: DailyCaps
    ready: ReadySessions
    questions: OpenQuestions
    sender: Sender
    up_since: datetime
    telegram_set_up: bool


async def status_of(parts: StatusParts, safe_mode: bool) -> str:
    """Give the status text as it is now, or say why it could not be read."""
    used = await parts.caps.used()
    if isinstance(used, Failure):
        return NOT_READ.format(message=used.message)
    working = None
    if parts.ready.working is not None:
        events = await parts.log.read(parts.ready.working, 0)
        if isinstance(events, Failure):
            return NOT_READ.format(message=events.message)
        working = working_of(parts.ready.working, events)
    asking: list[Asking] = []
    for question in parts.questions.for_routing():
        events = await parts.log.read(question.session_id, 0)
        if isinstance(events, Failure):
            return NOT_READ.format(message=events.message)
        asked = asking_of(question.session_id, events)
        if asked is not None:
            asking.append(asked)
    cap_micro_dollars, cap_runs = parts.caps.caps
    return status_text(
        StatusFacts(
            now=parts.clock.now(),
            zone=parts.zone,
            safe_mode=safe_mode,
            up_since=parts.up_since,
            working=working,
            asking=tuple(asking),
            spent_micro_dollars=used[0],
            cap_micro_dollars=cap_micro_dollars,
            runs=used[1],
            cap_runs=cap_runs,
            telegram_set_up=parts.telegram_set_up,
            telegram_stopped=parts.sender.stopped.get("telegram"),
        )
    )
