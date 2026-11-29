"""The service's status, as lines of text, from what is saved and what it is doing."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from lamplighter.core.event_types import MODEL_REQUEST
from lamplighter.core.harness_texts import dollars
from lamplighter.core.progress_text import open_run_id
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import RUN_STARTED, Event

SAFE_LINE = "Safe mode: the service crashed again and again."
IDLE_LINE = "Nothing is running."
NO_TELEGRAM_LINE = "Telegram: not set up."


@dataclass(frozen=True, slots=True)
class Working:
    """The session the worker carries on: its run's step and when the run began."""

    session_id: str
    step: int
    since: str


@dataclass(frozen=True, slots=True)
class Asking:
    """A question waiting for your answer: its tool, its session, and when it closes."""

    tool: str
    session_id: str
    closes_at: str


@dataclass(frozen=True, slots=True)
class StatusFacts:
    """Everything the status says, gathered at one moment.

    Times are in the saved time form or aware datetimes, and are shown in
    `zone`. `telegram_stopped` is why the Telegram channel stopped, if it
    did, and `telegram_set_up` is False when the service has no Telegram
    channel at all.
    """

    now: datetime
    zone: ZoneInfo
    safe_mode: bool
    up_since: datetime
    working: Working | None
    asking: tuple[Asking, ...]
    spent_micro_dollars: int
    cap_micro_dollars: int
    runs: int
    cap_runs: int
    telegram_set_up: bool
    telegram_stopped: str | None


def status_text(facts: StatusFacts) -> str:
    """Give the status, one line for each thing it has to say."""
    lines = [SAFE_LINE] if facts.safe_mode else []
    up = facts.up_since.astimezone(facts.zone).strftime("%Y-%m-%d %H:%M")
    lines.append(f"Up since {up} ({_duration(facts.up_since, facts.now)}).")
    working = facts.working
    if working is None:
        lines.append(IDLE_LINE)
    else:
        since = datetime.fromisoformat(working.since)
        lines.append(
            f"Working: {working.session_id[:8]}, step {working.step},"
            f" for {_duration(since, facts.now)}."
        )
    for asked in facts.asking:
        closes = _clock(asked.closes_at, facts.zone)
        lines.append(
            f"Waiting for your answer: {asked.tool} in {asked.session_id[:8]},"
            f" closes {closes}."
        )
    lines.append(
        f"Today (UTC): ${dollars(facts.spent_micro_dollars)}"
        f" of ${dollars(facts.cap_micro_dollars)},"
        f" {facts.runs} of {facts.cap_runs} runs."
    )
    if not facts.telegram_set_up:
        lines.append(NO_TELEGRAM_LINE)
    elif facts.telegram_stopped is not None:
        lines.append(f"Telegram: stopped, {facts.telegram_stopped}")
    return "\n".join(lines)


def working_of(session_id: str, events: Sequence[Event]) -> Working | None:
    """Give the session's open run as the status shows it, or None with none open."""
    run_id = open_run_id(events)
    if run_id is None:
        return None
    run = [event for event in events if event.run_id == run_id]
    started = [event.at for event in run if event.type == RUN_STARTED]
    steps = sum(1 for event in run if event.type == MODEL_REQUEST)
    return Working(session_id, steps, started[0] if started else run[0].at)


def asking_of(session_id: str, events: Sequence[Event]) -> Asking | None:
    """Give the question the session's open run waits on, or None."""
    view = view_of(events)
    if not isinstance(view, RunView):
        return None
    for call in view.open_calls:
        request = call.request
        if request is not None and not request.closed:
            return Asking(call.call.name, session_id, request.expires_at)
    return None


def _duration(start: datetime, end: datetime) -> str:
    # Rounded down to the minute, as the stamp line of a reply is.
    hours, minutes = divmod(max(0, int((end - start).total_seconds())) // 60, 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


def _clock(at: str, zone: ZoneInfo) -> str:
    return datetime.fromisoformat(at).astimezone(zone).strftime("%H:%M")
