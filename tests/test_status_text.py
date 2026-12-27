"""The status text, from facts gathered at one moment."""

import dataclasses
from datetime import timedelta
from zoneinfo import ZoneInfo

from lamplighter.core.event_types import MODEL_REQUEST
from lamplighter.core.rehearsals import shadow_inbound
from lamplighter.core.status_text import (
    JOBS_PROBLEM_LINE,
    NOT_COUNTED_LINE,
    PRIVATE_JOB,
    Asking,
    Health,
    JobName,
    NextJob,
    StatusFacts,
    Working,
    asking_of,
    job_name_of,
    next_jobs,
    status_text,
    working_of,
)
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import RUN_END, RUN_STARTED, USER_MESSAGE, Event
from tests.fake_clock import START
from tests.run_history import SESSION, History
from tests.schedule_kit import disabled, job, jobs_file, utc
from tests.test_job_runs import row_of
from tests.test_request_moves import UNTIL, closed, waiting

# Chatham is 13 hours and 45 minutes ahead of UTC in its summer.
ZONE = ZoneInfo("Pacific/Chatham")
FACTS = StatusFacts(
    now=START,
    zone=ZONE,
    safe_mode=False,
    up_since=START - timedelta(hours=2, minutes=5, seconds=30),
    working=(),
    asking=(),
    spent_micro_dollars=1_234_567,
    cap_micro_dollars=3_000_000,
    runs=7,
    counted_day="2026-11-26",
    counted_zone="UTC",
    cap_runs=100,
    unpriced_calls=0,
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
        "Up since Nov 26, 7:14 PM (2 h 5 min).\n"
        "Nothing is running.\n"
        "Today (UTC): $1.23 of $3.00, 7 of 100 runs.\n"
        "Heartbeat: no ping has got through yet."
    )


def test_a_pause_of_all_work_is_said_with_when_it_began() -> None:
    facts = dataclasses.replace(FACTS, paused_since="2026-11-26T07:30:00.000Z")
    # Before what is at work, which can still be a chat.
    assert status_text(facts).splitlines()[1:3] == [
        "You paused all work but your chats, since Nov 26, 9:15 PM.",
        "Nothing is running.",
    ]


def test_every_line_in_its_order() -> None:
    facts = dataclasses.replace(
        FACTS,
        safe_mode=True,
        up_since=START - timedelta(seconds=59),
        working=(Working("0123456789abcdef", 3, "2026-11-26T07:30:00.000Z"),),
        asking=(
            Asking("shell", "fedcba9876543210", "2026-11-26T07:45:00.000Z", "ap-1"),
            Asking(
                "write_file", "0011223344556677", "2026-11-28T08:00:00.000Z", "ap-2"
            ),
        ),
        telegram_stopped="Unauthorized.",
        telegram_taken_since="2026-11-26T07:17:00.000Z",
        from_others=4,
        last_ping=START - timedelta(minutes=3),
        health=(
            Health("Phoenix", None),
            Health("Local model", START - timedelta(minutes=10)),
        ),
    )
    assert status_text(facts).splitlines() == [
        "Safe mode: the service crashed again and again.",
        "Up since Nov 26, 9:19 PM (0 min).",
        "Working: 01234567, step 3, for 5 min.",
        "Waiting for your answer: shell in fedcba98, closes 9:30 PM.",
        "Waiting for your answer: write_file in 00112233, closes Nov 28, 9:45 PM.",
        "Today (UTC): $1.23 of $3.00, 7 of 100 runs.",
        "Heartbeat: last ping 9:17 PM.",
        "Phoenix: answering. Local model: not answering since 9:10 PM.",
        "Messages from others dropped since the start: 4.",
        "Telegram: another program is reading this bot's messages since 9:02 PM.",
        "Telegram: stopped, Unauthorized.",
    ]


def test_the_copies_no_run_held_at_the_start_are_counted_before_the_spend() -> None:
    one = status_text(dataclasses.replace(FACTS, unused_copies=1)).splitlines()
    assert one[2:4] == [
        "At the start, no open run was working in 1 workspace."
        " lamplighter code list shows it.",
        "Today (UTC): $1.23 of $3.00, 7 of 100 runs.",
    ]
    three = status_text(dataclasses.replace(FACTS, unused_copies=3)).splitlines()
    assert three[2] == (
        "At the start, no open run was working in 3 workspaces."
        " lamplighter code list shows them."
    )
    none = status_text(dataclasses.replace(FACTS, unused_copies=0)).splitlines()
    assert none[2].startswith("Today (UTC):")
    not_yet = status_text(dataclasses.replace(FACTS, unused_copies=None)).splitlines()
    assert not_yet[2:4] == [
        NOT_COUNTED_LINE,
        "Today (UTC): $1.23 of $3.00, 7 of 100 runs.",
    ]


def test_with_no_telegram_channel_it_says_so() -> None:
    facts = dataclasses.replace(
        FACTS,
        telegram_set_up=False,
        telegram_stopped="x",
        telegram_taken_since="2026-11-26T07:17:00.000Z",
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
    assert asking_of(SESSION, history.events) == Asking("wait", SESSION, UNTIL, "ap-1")
    closed(history, "approval_expired")
    assert asking_of(SESSION, history.events) is None
    assert asking_of(SESSION, History().start().events) is None


NOTES = JobName("notes", private=False)
DIARY = JobName("diary", private=True)


def test_a_job_s_session_is_named_by_its_job_and_a_private_one_not_off_the_mac() -> (
    None
):
    facts = dataclasses.replace(
        FACTS,
        working=(Working("0123456789abcdef", 1, "2026-11-26T07:30:00.000Z", NOTES),),
        asking=(
            Asking(
                "shell", "fedcba9876543210", "2026-11-26T07:45:00.000Z", "ap-1", DIARY
            ),
        ),
    )
    on_mac = status_text(facts).splitlines()
    assert on_mac[1:3] == [
        "Working: job notes, step 1, for 5 min.",
        "Waiting for your answer: shell in job diary, closes 9:30 PM.",
    ]
    off_mac = status_text(dataclasses.replace(facts, leaves_mac=True)).splitlines()
    assert off_mac[1:3] == [
        "Working: job notes, step 1, for 5 min.",
        f"Waiting for your answer: shell in {PRIVATE_JOB}, closes 9:30 PM.",
    ]


def test_the_next_line_and_the_problem_line_come_before_the_day_s_spend() -> None:
    soon = NextJob(NOTES, START + timedelta(minutes=10))
    later = NextJob(DIARY, START + timedelta(days=1))
    problem = 'jobs.toml: job "diary": every_minutes must divide 1440.'
    facts = dataclasses.replace(FACTS, next_jobs=(soon, later), jobs_problem=problem)
    on_mac = status_text(facts).splitlines()
    assert on_mac[2:5] == [
        "Next: job notes at 9:30 PM Thu, job diary at 9:20 PM Fri.",
        problem,
        "Today (UTC): $1.23 of $3.00, 7 of 100 runs.",
    ]
    off_mac = status_text(dataclasses.replace(facts, leaves_mac=True)).splitlines()
    assert off_mac[2:4] == [
        f"Next: job notes at 9:30 PM Thu, {PRIVATE_JOB} at 9:20 PM Fri.",
        JOBS_PROBLEM_LINE,
    ]


def test_with_no_jobs_and_no_problem_neither_line_shows() -> None:
    assert "Next:" not in status_text(FACTS)
    assert next_jobs(None, START) == ()


def test_the_next_jobs_are_the_soonest_enabled_few_ties_by_id() -> None:
    now = utc("2026-11-26 07:35")
    found = next_jobs(
        jobs_file(
            job("weekly", times=("09:00",), days=("mon",)),
            job("b-quarter", every_minutes=15),
            job("a-quarter", every_minutes=15),
            disabled(job("off", every_minutes=5)),
            job("past", once="2026-01-01T09:00"),
            job("hourly", every_minutes=60),
        ),
        now,
    )
    assert [(n.job.job_id, n.at) for n in found] == [
        ("a-quarter", utc("2026-11-26 07:45")),
        ("b-quarter", utc("2026-11-26 07:45")),
        ("hourly", utc("2026-11-26 08:00")),
    ]


def with_job_id(history: History, job_id: str) -> list[Event]:
    # The first message as a job's brief saves it, with the job's id.
    return [
        dataclasses.replace(e, payload={**e.payload, "job_id": job_id})
        if e.type == USER_MESSAGE
        else e
        for e in history.events
    ]


def test_a_session_s_job_is_read_from_its_first_message() -> None:
    assert job_name_of(History().start().events) is None
    assert job_name_of(with_job_id(History().start(), "notes")) == NOTES
    private = with_job_id(History().start(private=True), "diary")
    assert job_name_of(private) == DIARY
    assert working_of(SESSION, private) == Working(SESSION, 0, private[1].at, DIARY)


def test_a_rehearsal_is_named_as_one_and_not_as_its_job() -> None:
    row = row_of()
    history = History().start()
    at = next(i for i, e in enumerate(history.events) if e.type == USER_MESSAGE)
    history.events[at] = dataclasses.replace(
        history.events[at],
        payload=user_message_payload(shadow_inbound(row, "b" * 64)),
    )
    found = job_name_of(history.events)
    assert found == JobName("morning-notes", private=False, rehearsal=True)
    facts = dataclasses.replace(
        FACTS,
        working=(Working("0123456789abcdef", 2, "2026-11-26T07:30:00.000Z", found),),
    )
    assert status_text(facts).splitlines()[1] == (
        "Working: a rehearsal of job morning-notes, step 2, for 5 min."
    )


def test_a_question_in_a_job_s_session_names_the_job() -> None:
    history = waiting()
    events = with_job_id(history, "notes")
    assert asking_of(SESSION, events) == Asking("wait", SESSION, UNTIL, "ap-1", NOTES)


def test_each_lane_s_run_has_its_own_working_line() -> None:
    facts = dataclasses.replace(
        FACTS,
        working=(
            Working("0123456789abcdef", 3, "2026-11-26T07:30:00.000Z"),
            Working("fedcba9876543210", 12, "2026-11-26T07:20:00.000Z"),
        ),
    )
    assert status_text(facts).splitlines()[1:3] == [
        "Working: 01234567, step 3, for 5 min.",
        "Working: fedcba98, step 12, for 15 min.",
    ]


def test_a_day_counted_in_your_zone_is_named_by_it() -> None:
    yours = dataclasses.replace(FACTS, counted_zone="Asia/Kolkata")
    assert "Today (Asia/Kolkata): $1.23 of $3.00, 7 of 100 runs." in (
        status_text(yours).splitlines()
    )
