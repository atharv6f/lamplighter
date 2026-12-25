"""The progress lines of a run, worked out from its events."""

from zoneinfo import ZoneInfo

from lamplighter.core.event_types import COMPACTION_REQUEST, MODEL_REQUEST, TOOL_INTENT
from lamplighter.core.progress_text import finished_line, open_run_id, working_line
from lamplighter.ports import RUN_END, RUN_STARTED, Event, JsonObject

ZONE = ZoneInfo("Asia/Kathmandu")


def event(
    seq: int, kind: str, run_id: str | None, at: str, payload: JsonObject | None = None
) -> Event:
    return Event(
        session_id="sess-a",
        seq=seq,
        pos=seq,
        event_id=f"e{seq}",
        type=kind,
        v=1,
        payload=payload or {},
        at=at,
        run_id=run_id,
        step=None,
        duration_ms=None,
        cause=None,
    )


FIRST = [
    event(1, RUN_STARTED, "r1", "2026-11-26T07:00:00.000Z"),
    event(2, MODEL_REQUEST, "r1", "2026-11-26T07:00:01.000Z"),
    event(3, TOOL_INTENT, "r1", "2026-11-26T07:00:02.000Z", {"name": "shell"}),
    event(4, MODEL_REQUEST, "r1", "2026-11-26T07:00:09.000Z"),
    event(5, TOOL_INTENT, "r1", "2026-11-26T07:00:10.000Z", {"name": "read_file"}),
    event(6, RUN_END, "r1", "2026-11-26T07:10:30.000Z"),
]
SECOND = [
    event(7, RUN_STARTED, "r2", "2026-11-26T08:00:00.000Z"),
    event(8, MODEL_REQUEST, "r2", "2026-11-26T08:00:01.000Z"),
]


def test_the_working_line_counts_model_calls_and_names_the_last_tool() -> None:
    # Kathmandu is five hours and 45 minutes ahead of UTC.
    assert working_line(FIRST[:5], "r1", ZONE) == (
        "Working: step 2, read_file. Started 12:45 PM."
    )


def test_a_run_that_has_called_no_tool_is_thinking() -> None:
    assert working_line([*FIRST, *SECOND], "r2", ZONE) == (
        "Working: step 1, thinking. Started 1:45 PM."
    )


def test_the_finished_line_gives_the_end_time_and_the_steps() -> None:
    assert finished_line([*FIRST, *SECOND], "r1", ZONE) == (
        "Finished at 12:55 PM after 2 steps."
    )


def test_a_run_of_one_step_says_step() -> None:
    ended = [*SECOND, event(9, RUN_END, "r2", "2026-11-26T08:00:05.000Z")]
    assert finished_line(ended, "r2", ZONE) == "Finished at 1:45 PM after 1 step."


def test_a_compaction_counts_as_a_step() -> None:
    compacted = [
        *SECOND,
        event(9, COMPACTION_REQUEST, "r2", "2026-11-26T08:00:05.000Z"),
        event(10, MODEL_REQUEST, "r2", "2026-11-26T08:00:09.000Z"),
    ]
    assert working_line(compacted, "r2", ZONE) == (
        "Working: step 3, thinking. Started 1:45 PM."
    )


def test_the_open_run_is_the_last_one_started_and_not_ended() -> None:
    assert open_run_id(FIRST[:5]) == "r1"
    assert open_run_id(FIRST) is None
    assert open_run_id([*FIRST, *SECOND]) == "r2"
    assert open_run_id([]) is None
