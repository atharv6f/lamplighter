"""A stretch run calm: the service in its outside world, with you answering as drawn.

Each test runs the whole service on the jumping loop, so hours take no
real time. The made-up stretches here are short and hold one thing each
to look at; the drawn ones are the stretches the seeds give.
"""

import dataclasses
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from lamplighter.ports import Event
from lamplighter.ports.owner_records import Question
from tests.invariants import Saved, of, open_jobs
from tests.service_table.world import open_now
from tests.sim import service_parts, simulate
from tests.sim.clock import START
from tests.sim.made_up_stretches import HOUR_S, asking
from tests.sim.outside import (
    WORK_S,
    Outside,
    deadline,
    is_quiet,
    new_outside,
    stretch_end,
)
from tests.sim.simulate import LOOK_S, run_calm, stretch_problems
from tests.sim.stretch import (
    Call,
    Message,
    Stretch,
    StretchCheck,
    StretchJob,
    Turn,
    draw_stretch,
)
from tests.sim.you_at_terminal import Typed
from tests.store_reading import read_saved

# Pacific/Auckland is 13 hours ahead in March, so this is half an hour
# after the stretch's start.
SOON_THERE = "13:30"


def _played(stretch: Stretch, root: Path) -> Outside:
    outside = new_outside(stretch, root)
    run_calm(outside)
    assert stretch_problems(outside) == []
    return outside


def _session_id(saved: Saved, text: str) -> str:
    [row] = [row for row in saved.inbox if row.inbound.text == text]
    assert row.routed is not None
    return row.routed[0]


def _session_of(saved: Saved, text: str) -> tuple[Event, ...]:
    return saved.events[_session_id(saved, text)]


def _closings(events: tuple[Event, ...]) -> list[tuple[str, object]]:
    closings = of(
        events, "approval_answered", "approval_expired", "approval_superseded"
    )
    return [(closing.type, closing.payload.get("answer")) for closing in closings]


def _message(stretch: Stretch, number: int) -> str:
    return stretch.messages[number - 1].text


def test_you_answer_each_question_on_telegram_as_drawn(root: Path) -> None:
    stretch = asking(
        [
            ("telegram", "book", "yes"),
            ("telegram", "book", "no"),
            ("telegram", "book", "none"),
            ("telegram", "book", "late"),
            ("telegram", "book", "wrong"),
            ("telegram", "launch", "yes"),
        ]
    )
    outside = _played(stretch, root)
    saved = outside.saved()
    # Your messages on Telegram are one session's, as no `/new` comes.
    closed = _closings(_session_of(saved, _message(stretch, 1)))
    assert closed == [
        ("approval_answered", "yes"),
        ("approval_answered", "no"),
        ("approval_expired", None),
        ("approval_expired", None),
        ("approval_superseded", None),
        ("approval_answered", "yes"),
    ]
    # A yes runs the call, and nothing else does.
    assert [change for change, _ in outside.made.changed] == ["book", "launch"]
    late = [out.text for out in outside.shown if "already closed" in out.text]
    assert len(late) == 1


def test_a_question_that_needs_its_code_gets_the_code(root: Path) -> None:
    stretch = asking([("telegram", "launch", "yes")])
    outside = _played(stretch, root)
    [asked] = of(outside.saved().every_event(), "approval_asked")
    assert asked.payload["code_reason"] is not None
    assert [change for change, _ in outside.made.changed] == ["launch"]


def test_you_answer_each_question_at_the_terminal_as_drawn(root: Path) -> None:
    stretch = asking(
        [
            ("terminal", "book", "yes"),
            ("terminal", "book", "no"),
            ("terminal", "book", "late"),
            ("terminal", "book", "wrong"),
            ("terminal", "launch", "yes"),
        ]
    )
    outside = _played(stretch, root)
    saved = outside.saved()
    # Every message of yours at the terminal is in your one session.
    session = _session_id(saved, _message(stretch, 1))
    assert outside.you.session_id == session
    closed = _closings(saved.events[session])
    assert closed == [
        ("approval_answered", "yes"),
        ("approval_answered", "no"),
        ("approval_expired", None),
        ("approval_superseded", None),
        ("approval_answered", "yes"),
    ]
    assert [change for change, _ in outside.made.changed] == ["book", "launch"]


def test_a_kept_job_s_reply_is_read_at_the_terminal(root: Path) -> None:
    job = StretchJob(
        job_id="job-1",
        every_minutes=None,
        daily_at=SOON_THERE,
        catch_up_hours=0,
        kept_here=True,
        check=None,
        brief="[job-1] A made-up chore, number 1.",
    )
    stretch = asking([("telegram", "book", "yes")], jobs=(job,))
    outside = _played(stretch, root)
    [row] = outside.saved().occurrences
    assert row.state == "ok"
    replies = [out for out in outside.shown if out.session_id == row.session_id]
    assert [out.text.partition("\n")[0] for out in replies] == [
        "[job-1] A made-up answer."
    ]


def test_the_open_jobs_at_a_tick_are_read_from_its_unsettled_rows(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Each look reads the jobs open from the whole store too, to compare.
    looks: list[tuple[frozenset[str], frozenset[str]]] = []

    def both(store: Path) -> frozenset[str]:
        unsettled = open_now(store)
        looks.append((unsettled, open_jobs(read_saved(store))))
        return unsettled

    monkeypatch.setattr(service_parts, "open_now", both)
    job = StretchJob(
        job_id="job-1",
        every_minutes=30,
        daily_at=None,
        catch_up_hours=0,
        kept_here=False,
        check=None,
        brief="[job-1] A made-up chore, number 1.",
    )
    _played(asking([("telegram", "book", "yes")], jobs=(job,)), root)
    assert [whole for _, whole in looks] == [unsettled for unsettled, _ in looks]
    assert any(unsettled for unsettled, _ in looks)


def test_an_answer_to_an_older_reply_goes_to_its_session(root: Path) -> None:
    said = [
        Message("telegram", 1 * HOUR_S, "say", "[m1] A made-up message, number 1."),
        Message("telegram", 2 * HOUR_S, "new", "/new"),
        Message("telegram", 3 * HOUR_S, "say", "[m3] A made-up message, number 3."),
        Message("telegram", 4 * HOUR_S, "answer_older", "[m4] A made-up message."),
    ]
    turns = tuple(
        Turn(tag, (), f"[{tag}] A made-up answer.")
        for tag in ("m1", "m3", "m4", "last-telegram")
    )
    barrier = (Message("telegram", 6 * HOUR_S, "say", "[last-telegram] Made up."),)
    stretch = Stretch(1, 0, "Pacific/Auckland", False, tuple(said), (), turns, barrier)
    saved = _played(stretch, root).saved()
    first = _session_id(saved, said[0].text)
    assert _session_id(saved, said[3].text) == first
    assert _session_id(saved, said[2].text) != first


def test_a_job_s_question_after_the_stretch_s_end_is_said_no_to(root: Path) -> None:
    # Jobs that ask on every run, with an answer you never give, can hold
    # a question open at every moment, so the world never goes quiet. A
    # question asked after the stretch's end is said no to at once, and
    # does not move the deadline. Here job-1 asks in the stretch, and its
    # question keeps the world busy past the time job-2 asks, after it.
    jobs = (
        _job("job-1", every_minutes=15, daily_at=None),
        # 08:00 UTC, two hours after your last word at 06:00.
        _job("job-2", every_minutes=None, daily_at="21:00"),
    )
    stretch = asking([("telegram", "book", "yes")], jobs=jobs)
    books = {
        f"job-{n}": Call(f"call-{8 + n}", "book", {"slot": f"job-slot-{n}"}, "none")
        for n in (1, 2)
    }
    turns = tuple(
        Turn(t.tag, ((books[t.tag],),), t.text) if t.tag in books else t
        for t in stretch.turns
    )
    outside = _played(dataclasses.replace(stretch, turns=turns), root)
    saved = outside.saved()
    end = stretch_end(outside.stretch)
    asked = of(saved.every_event(), "approval_asked")
    before = [e for e in asked if datetime.fromisoformat(e.at) <= end]
    # job-1 goes on asking too: a question of its last run holds no next one up.
    after = [e for e in asked if datetime.fromisoformat(e.at) > end]
    assert "2026-03-07T08" in {e.at[:13] for e in after}
    for each in after:
        assert ("approval_answered", "no") in _closings(saved.events[each.session_id])
    closes = max(datetime.fromisoformat(str(e.payload["expires_at"])) for e in before)
    work = timedelta(seconds=WORK_S + outside.down_s)
    assert deadline(outside) == closes + work


def test_wrong_digits_for_what_a_job_put_aside_bring_one_more_question(
    root: Path,
) -> None:
    # Your line of digits ends the run that asks, and you are asked again after it.
    # You say no then, or every line would bring the next question.
    # A kept job's question is answered on the Mac, by a line in its own session.
    job = _job("job-1", every_minutes=None, daily_at="14:00")
    job = dataclasses.replace(job, kept_here=True)
    stretch = asking([("telegram", "book", "yes")], jobs=(job,))
    book = Call("call-9", "book", {"slot": "job-slot"}, "wrong")
    turns = tuple(
        Turn(t.tag, ((book,),), t.text) if t.tag == "job-1" else t
        for t in stretch.turns
    )
    outside = _played(dataclasses.replace(stretch, turns=turns), root)
    [events] = [
        events
        for events in outside.saved().events.values()
        if any(e.payload.get("trigger") == "follow_up" for e in events)
    ]
    assert _closings(events) == [
        ("approval_superseded", None),
        ("approval_answered", "no"),
    ]


def _job(job_id: str, every_minutes: int | None, daily_at: str | None) -> StretchJob:
    return StretchJob(
        job_id=job_id,
        every_minutes=every_minutes,
        daily_at=daily_at,
        catch_up_hours=0,
        kept_here=False,
        check=None,
        brief=f"[{job_id}] A made-up chore.",
    )


def test_the_first_drawn_stretch_runs_calm_with_no_rule_broken(root: Path) -> None:
    _played(draw_stretch(0), root)


def test_a_failure_of_yours_at_telegram_is_a_problem(root: Path) -> None:
    # Your answer is looked up by the stretch's call, which a stretch with
    # no turns lacks, so you fail inside Telegram's answer to the service.
    stretch = asking([("telegram", "book", "yes")])
    outside = new_outside(stretch, root)
    outside.stretch = dataclasses.replace(stretch, turns=())
    run_calm(outside)
    assert any(
        line.startswith("outside: you failed at Telegram: KeyError")
        for line in stretch_problems(outside)
    )


def test_a_failure_of_yours_at_the_terminal_is_a_problem(root: Path) -> None:
    stretch = asking([("terminal", "book", "yes")])
    outside = new_outside(stretch, root)

    def fails(question: Question) -> list[Typed]:
        raise LookupError("a made-up failure")

    outside.you.asked = fails
    run_calm(outside)
    assert "outside: you failed at the terminal: LookupError('a made-up failure')" in (
        stretch_problems(outside)
    )


def test_a_run_that_never_went_quiet_is_a_problem(root: Path) -> None:
    outside = _played(asking([("telegram", "book", "yes")]), root)
    outside.quiet_at = None
    assert stretch_problems(outside) == ["went_quiet: work was left at the deadline"]


def test_a_run_past_its_deadline_is_stopped(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def never_quiet(outside: Outside) -> bool:
        return False

    monkeypatch.setattr(simulate, "is_quiet", never_quiet)
    stretch = asking([("telegram", "book", "yes")])
    outside = new_outside(stretch, root)
    run_calm(outside)
    # Six hours after your last message, which comes after the question's
    # close, at the first look past it.
    [last] = stretch.barrier
    ends = START + timedelta(seconds=last.at_s + 6 * HOUR_S)
    assert ends <= outside.clock.now() < ends + timedelta(seconds=LOOK_S)
    assert stretch_problems(outside) == ["went_quiet: work was left at the deadline"]


def test_a_failure_of_the_look_for_quiet_stops_the_run(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(outside: Outside) -> bool:
        raise LookupError("a made-up failure")

    monkeypatch.setattr(simulate, "is_quiet", fails)
    outside = new_outside(asking([("telegram", "book", "yes")]), root)
    run_calm(outside)
    assert (
        "outside: the look for quiet failed: LookupError('a made-up failure')"
        in stretch_problems(outside)
    )


def test_a_question_left_open_holds_the_run_until_it_closes(root: Path) -> None:
    # Everything else is done two minutes after the question, which closes
    # with no answer half an hour after it is asked. It is asked at the
    # terminal, since a message of yours in its own session sets it aside.
    said = Message("terminal", HOUR_S, "say", "[m1] A made-up message, number 1.")
    call = Call("call-1", "book", {"slot": "slot-1"}, "none")
    turns = (
        Turn("m1", ((call,),), "[m1] A made-up answer."),
        Turn("last-telegram", (), "[last-telegram] A made-up answer."),
    )
    barrier = (Message("telegram", HOUR_S + 120, "say", "[last-telegram] Made up."),)
    stretch = Stretch(1, 0, "Pacific/Auckland", True, (said,), (), turns, barrier)
    outside = _played(stretch, root)
    assert _closings(_session_of(outside.saved(), said.text)) == [
        ("approval_expired", None)
    ]


def test_a_line_left_to_type_is_not_quiet(root: Path) -> None:
    outside = _played(asking([("telegram", "book", "yes")]), root)
    assert is_quiet(outside)
    outside.you.add([outside.you.line(outside.clock.now(), None, "Made up.")])
    assert not is_quiet(outside)


@pytest.mark.parametrize("state", ["running", "waiting"])
def test_a_job_s_run_still_open_is_not_quiet(root: Path, state: str) -> None:
    job = _job("job-1", every_minutes=60, daily_at=None)
    outside = _played(asking([("telegram", "book", "yes")], jobs=(job,)), root)
    assert is_quiet(outside)
    connection = sqlite3.connect(outside.store / "state.db", isolation_level=None)
    connection.execute(
        "UPDATE occurrences SET state = ? WHERE key ="
        " (SELECT max(key) FROM occurrences)",
        (state,),
    )
    connection.close()
    assert not is_quiet(outside)


def test_a_run_still_open_is_seen_without_reading_the_whole_store(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # What a job put aside is asked about for hours, and the world looks each minute.
    outside = _played(asking([("telegram", "book", "yes")]), root)
    assert is_quiet(outside)
    connection = sqlite3.connect(outside.store / "state.db", isolation_level=None)
    connection.execute(
        "DELETE FROM events WHERE pos = (SELECT max(pos) FROM events"
        " WHERE type = 'run_end')"
    )
    connection.close()

    def whole(_outside: Outside) -> Saved:
        raise AssertionError("The whole store was read.")

    monkeypatch.setattr(Outside, "saved", whole)
    assert not is_quiet(outside)


CHECKED = dataclasses.replace(
    asking([("telegram", "book", "yes")]), check=StretchCheck((HOUR_S,), (1,))
)


def _write(outside: Outside, *statements: str) -> None:
    connection = sqlite3.connect(outside.store / "state.db", isolation_level=None)
    for statement in statements:
        assert connection.execute(statement).rowcount == 1, statement
    connection.close()


@pytest.mark.parametrize(
    "still_to_do",
    [
        # A message that came and that no look has taken.
        "UPDATE mail_marks SET place = '0'",
        "UPDATE mail_marks SET place = NULL, at = '2026-01-01T00:00:00Z'",
        # The service has not seen the check yet.
        "DELETE FROM mail_marks",
        # A look that failed long ago is made again.
        "UPDATE occurrences SET state = 'failed'",
        # What was found has not been told, and it's day.
        "UPDATE findings SET due_at = NULL, told_at = NULL",
    ],
)
def test_what_the_check_still_has_to_begin_is_not_quiet(
    root: Path, still_to_do: str
) -> None:
    outside = _played(CHECKED, root)
    assert is_quiet(outside)
    _write(outside, still_to_do)
    assert not is_quiet(outside)


def test_a_job_s_time_due_and_not_yet_ticked_is_not_quiet(root: Path) -> None:
    # The ticker writes a time at its next tick after the time is due, and
    # starts its run then, which may be at the very moment the world looks.
    job = StretchJob(
        job_id="job-1",
        every_minutes=60,
        daily_at=None,
        catch_up_hours=0,
        kept_here=False,
        check=None,
        brief="[job-1] A made-up chore, number 1.",
    )
    outside = _played(asking([("telegram", "book", "yes")], jobs=(job,)), root)
    assert is_quiet(outside)
    outside.time.advance(HOUR_S)
    assert not is_quiet(outside)
