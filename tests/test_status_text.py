"""The status text, from facts gathered at one moment."""

import dataclasses
from datetime import timedelta
from zoneinfo import ZoneInfo

from lamplighter.core.event_types import MODEL_REQUEST
from lamplighter.core.status_text import (
    Asking,
    Health,
    StatusFacts,
    Working,
    asking_of,
    status_text,
    working_of,
)
from lamplighter.ports import RUN_END, RUN_STARTED, Event
from tests.fake_clock import START
from tests.run_history import SESSION, History
from tests.test_request_moves import UNTIL, closed, waiting

# Chatham is 13 hours and 45 minutes ahead of UTC in its summer.
ZONE = ZoneInfo("Pacific/Chatham")
FACTS = StatusFacts(
    now=START,
    zone=ZONE,
    safe_mode=False,
    up_since=START - timedelta(hours=2, minutes=5, seconds=30),
    working=None,
    asking=(),
    spent_micro_dollars=1_234_567,
    cap_micro_dollars=3_000_000,
    runs=7,
    cap_runs=100,
    telegram_set_up=True,
    telegram_stopped=None,
    telegram_taken_since=None,
    from_others=0,
    heartbeat_set_up=True,
    last_ping=None,
    health=(),
)


def test_an_idle_service_says_when_it_started_and_what_today_cost() -> None:
    assert status_text(FACTS) == (
        "Up since 2026-11-26 19:14 (2 h 5 min).\n"
        "Nothing is running.\n"
        "Today (UTC): $1.23 of $3.00, 7 of 100 runs.\n"
        "Heartbeat: no ping has got through yet."
    )


def test_every_line_in_its_order() -> None:
    facts = dataclasses.replace(
        FACTS,
        safe_mode=True,
        up_since=START - timedelta(seconds=59),
        working=Working("0123456789abcdef", 3, "2026-11-26T07:30:00.000Z"),
        asking=(
            Asking("shell", "fedcba9876543210", "2026-11-26T07:45:00.000Z"),
            Asking("write_file", "0011223344556677", "2026-11-26T08:00:00.000Z"),
        ),
        telegram_stopped="Unauthorized.",
        telegram_taken_since="21:02",
        from_others=4,
        last_ping=START - timedelta(minutes=3),
        health=(
            Health("Phoenix", None),
            Health("Local model", START - timedelta(minutes=10)),
        ),
    )
    assert status_text(facts).splitlines() == [
        "Safe mode: the service crashed again and again.",
        "Up since 2026-11-26 21:19 (0 min).",
        "Working: 01234567, step 3, for 5 min.",
        "Waiting for your answer: shell in fedcba98, closes 21:30.",
        "Waiting for your answer: write_file in 00112233, closes 21:45.",
        "Today (UTC): $1.23 of $3.00, 7 of 100 runs.",
        "Heartbeat: last ping 21:17.",
        "Phoenix: answering. Local model: not answering since 21:10.",
        "Messages from others dropped since the start: 4.",
        "Telegram: another program is reading this bot's messages since 21:02.",
        "Telegram: stopped, Unauthorized.",
    ]


def test_with_no_telegram_channel_it_says_so() -> None:
    facts = dataclasses.replace(
        FACTS,
        telegram_set_up=False,
        telegram_stopped="x",
        telegram_taken_since="21:02",
        from_others=4,
    )
    assert status_text(facts).splitlines()[-1] == "Telegram: not set up."
    assert "dropped" not in status_text(facts)


def test_with_no_ping_url_or_no_ping_yet_it_says_so() -> None:
    lines = status_text(dataclasses.replace(FACTS, heartbeat_set_up=False))
    assert lines.splitlines()[-1] == "Heartbeat: not set up."
    assert "Heartbeat: no ping has got through yet." in status_text(FACTS)


def event(seq: int, kind: str, run_id: str, at: str) -> Event:
    return Event(
        session_id="sess-a",
        seq=seq,
        pos=seq,
        event_id=f"e{seq}",
        type=kind,
        v=1,
        payload={},
        at=at,
        run_id=run_id,
        step=None,
        duration_ms=None,
        cause=None,
    )


def test_the_working_session_counts_the_open_run_s_model_calls() -> None:
    events = [
        event(1, RUN_STARTED, "r1", "2026-11-26T07:00:00.000Z"),
        event(2, MODEL_REQUEST, "r1", "2026-11-26T07:00:01.000Z"),
        event(3, RUN_END, "r1", "2026-11-26T07:00:02.000Z"),
        event(4, RUN_STARTED, "r2", "2026-11-26T07:10:00.000Z"),
        event(5, MODEL_REQUEST, "r2", "2026-11-26T07:10:01.000Z"),
        event(6, MODEL_REQUEST, "r2", "2026-11-26T07:10:05.000Z"),
    ]
    assert working_of("sess-a", events) == Working(
        "sess-a", 2, "2026-11-26T07:10:00.000Z"
    )
    assert working_of("sess-a", events[:3]) is None


def test_the_question_waiting_is_named_by_its_tool_and_closing_time() -> None:
    history = waiting()
    assert asking_of(SESSION, history.events) == Asking("wait", SESSION, UNTIL)
    closed(history, "approval_expired")
    assert asking_of(SESSION, history.events) is None
    assert asking_of(SESSION, History().start().events) is None
