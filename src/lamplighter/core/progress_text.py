"""The two lines that show how a run is going, worked out from its events."""

from collections.abc import Sequence
from datetime import datetime
from zoneinfo import ZoneInfo

from lamplighter.core.counted import counted
from lamplighter.core.event_types import (
    COMPACTION_REQUEST,
    MODEL_REQUEST,
    TOOL_INTENT,
)
from lamplighter.ports import RUN_END, RUN_STARTED, Event


def open_run_id(events: Sequence[Event]) -> str | None:
    """Give the id of the session's run that has started and not ended, if any."""
    open_id: str | None = None
    for event in events:
        if event.type == RUN_STARTED:
            open_id = event.run_id
        elif event.type == RUN_END:
            open_id = None
    return open_id


def working_line(events: Sequence[Event], run_id: str, zone: ZoneInfo) -> str:
    """Give the line for the run while it works.

    Its step is the run's count of model calls so far, and the last call's
    tool is named, or "thinking" when the run has called no tool.
    """
    run = [event for event in events if event.run_id == run_id]
    tools = [event for event in run if event.type == TOOL_INTENT]
    doing = "thinking"
    if tools:
        name = tools[-1].payload.get("name")
        doing = name if isinstance(name, str) else doing
    return (
        f"Working: step {steps_in(run)}, {doing}."
        f" Started {_clock_time(_started_at(run), zone)}."
    )


def finished_line(events: Sequence[Event], run_id: str, zone: ZoneInfo) -> str:
    """Give the line for the run once it has ended, at its end's time."""
    run = [event for event in events if event.run_id == run_id]
    ended = [event.at for event in run if event.type == RUN_END]
    at = ended[-1] if ended else run[-1].at
    return (
        f"Finished at {_clock_time(at, zone)} after {counted(steps_in(run), 'step')}."
    )


def steps_in(run: Sequence[Event]) -> int:
    """Give how many steps a run's events have taken, a compaction among them."""
    # A compaction counts as a step, as the run itself counts it.
    return sum(1 for event in run if event.type in (MODEL_REQUEST, COMPACTION_REQUEST))


def _started_at(run: Sequence[Event]) -> str:
    started = [event.at for event in run if event.type == RUN_STARTED]
    return started[0] if started else run[0].at


def _clock_time(at: str, zone: ZoneInfo) -> str:
    return datetime.fromisoformat(at).astimezone(zone).strftime("%H:%M")
