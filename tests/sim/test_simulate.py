"""A stretch run calm: the service in its outside world, with you answering as drawn.

Each test runs the whole service on the jumping loop, so hours take no
real time. The made-up stretches here are short and hold one thing each
to look at; the drawn ones are the stretches the seeds give.
"""

import dataclasses
import shutil
import tempfile
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.ports import Event, JsonObject
from tests.invariants import Saved, of, open_jobs
from tests.service_table.scripted_terminal import Frame
from tests.service_table.world import open_now
from tests.sim import simulate
from tests.sim.clock import START
from tests.sim.outside import Outside, is_quiet, new_outside
from tests.sim.simulate import LOOK_S, run_calm, stretch_problems
from tests.sim.stretch import (
    Answer,
    Call,
    Message,
    Place,
    Stretch,
    StretchJob,
    Turn,
    draw_stretch,
)
from tests.sim.you_at_terminal import Typed
from tests.store_reading import read_saved

HOUR_S = 3600.0
# The drawn stretches the simulation's CI job runs, by seed from 0.
DRAWN = 10
# Pacific/Auckland is 13 hours ahead in March, so this is half an hour
# after the stretch's start.
SOON_THERE = "13:30"


@pytest.fixture
def root() -> Iterator[Path]:
    """Give an empty folder for a stretch's store."""
    folder = _new_root()
    yield folder
    shutil.rmtree(folder)


def _new_root() -> Path:
    # In memory where the system has a folder there: the service syncs its
    # heartbeat file at each tick, every 15 seconds, and on a disk those
    # syncs took a third of a stretch's time.
    shm = Path("/dev/shm")
    return Path(tempfile.mkdtemp(prefix="ll", dir=shm if shm.is_dir() else None))


def _asking(
    answers: list[tuple[Place, str, Answer]], jobs: tuple[StretchJob, ...] = ()
) -> Stretch:
    # One message every two hours, each with one call asked about and the
    # answer you give, then the last word at each place.
    messages: list[Message] = []
    turns: list[Turn] = []
    for number, (place, tool, answer) in enumerate(answers, start=1):
        tag = f"m{number}"
        text = f"[{tag}] A made-up message, number {number}."
        messages.append(Message(place, number * 2 * HOUR_S, "say", text))
        call = Call(f"call-{number}", tool, _arguments(tool, number), answer)
        turns.append(Turn(tag, ((call,),), f"[{tag}] A made-up answer."))
    end = (len(answers) + 2) * 2 * HOUR_S
    used = {place for place, _, _ in answers}
    places: list[Place] = (
        ["telegram", "terminal"] if "terminal" in used else ["telegram"]
    )
    barrier = tuple(
        Message(place, end, "say", f"[last-{place}] A made-up last word.")
        for place in places
    )
    turns += [Turn(f"last-{p}", (), f"[last-{p}] A made-up answer.") for p in places]
    turns += [Turn(job.job_id, (), f"[{job.job_id}] A made-up answer.") for job in jobs]
    return Stretch(
        seed=1,
        days=0,
        zone="Pacific/Auckland",
        terminal_chats="terminal" in places,
        messages=tuple(messages),
        jobs=jobs,
        turns=tuple(turns),
        barrier=barrier,
    )


def _arguments(tool: str, number: int) -> JsonObject:
    arguments: dict[str, JsonObject] = {
        "book": {"slot": f"slot-{number}"},
        "launch": {"what": f"thing-{number}"},
        "post": {"to": f"friend-{number}", "text": f"Made-up post {number}."},
    }
    return arguments[tool]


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
    stretch = _asking(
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
    stretch = _asking([("telegram", "launch", "yes")])
    outside = _played(stretch, root)
    [asked] = of(outside.saved().every_event(), "approval_asked")
    assert asked.payload["code_reason"] is not None
    assert [change for change, _ in outside.made.changed] == ["launch"]


def test_you_answer_each_question_at_the_terminal_as_drawn(root: Path) -> None:
    stretch = _asking(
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


def test_a_private_job_s_reply_is_read_at_the_terminal(root: Path) -> None:
    job = StretchJob(
        job_id="job-1",
        every_minutes=None,
        daily_at=SOON_THERE,
        catch_up_hours=0,
        private=True,
        check=None,
        brief="[job-1] A made-up chore, number 1.",
    )
    stretch = _asking([("telegram", "book", "yes")], jobs=(job,))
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

    monkeypatch.setattr(simulate, "open_now", both)
    job = StretchJob(
        job_id="job-1",
        every_minutes=30,
        daily_at=None,
        catch_up_hours=0,
        private=False,
        check=None,
        brief="[job-1] A made-up chore, number 1.",
    )
    _played(_asking([("telegram", "book", "yes")], jobs=(job,)), root)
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


def test_the_first_drawn_stretch_runs_calm_with_no_rule_broken(root: Path) -> None:
    _played(draw_stretch(0), root)


@pytest.mark.sim
def test_the_drawn_stretches_run_calm_with_no_rule_broken(
    request: pytest.FixtureRequest,
) -> None:
    # Each stretch takes some tens of seconds, so CI splits them with
    # `--part`, as it splits the crash tables' cells.
    index, count = (int(n) for n in str(request.config.getoption("--part")).split("/"))
    wrong: list[str] = []
    for seed in range(index, DRAWN, count):
        root = _new_root()
        outside = new_outside(draw_stretch(seed), root)
        run_calm(outside)
        wrong += [f"seed {seed}: {line}" for line in stretch_problems(outside)]
        shutil.rmtree(root)
    assert wrong == []


def test_a_failure_of_yours_at_telegram_is_a_problem(root: Path) -> None:
    # Your answer is looked up by the stretch's call, which a stretch with
    # no turns lacks, so you fail inside Telegram's answer to the service.
    stretch = _asking([("telegram", "book", "yes")])
    outside = new_outside(stretch, root)
    outside.stretch = dataclasses.replace(stretch, turns=())
    run_calm(outside)
    assert any(
        line.startswith("outside: you failed at Telegram: KeyError")
        for line in stretch_problems(outside)
    )


def test_a_failure_of_yours_at_the_terminal_is_a_problem(root: Path) -> None:
    stretch = _asking([("terminal", "book", "yes")])
    outside = new_outside(stretch, root)

    def fails(session: str, frame: Frame) -> list[Typed]:
        raise LookupError("a made-up failure")

    outside.you.asked = fails
    run_calm(outside)
    assert "outside: you failed at the terminal: LookupError('a made-up failure')" in (
        stretch_problems(outside)
    )


def test_a_run_that_never_went_quiet_is_a_problem(root: Path) -> None:
    outside = _played(_asking([("telegram", "book", "yes")]), root)
    outside.quiet_at = None
    assert stretch_problems(outside) == ["went_quiet: work was left at the deadline"]


def test_a_run_past_its_deadline_is_stopped(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def never_quiet(outside: Outside) -> bool:
        return False

    monkeypatch.setattr(simulate, "is_quiet", never_quiet)
    stretch = _asking([("telegram", "book", "yes")])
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
    outside = new_outside(_asking([("telegram", "book", "yes")]), root)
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
    outside = _played(_asking([("telegram", "book", "yes")]), root)
    assert is_quiet(outside)
    outside.you.add([outside.you.line(outside.clock.now(), None, "Made up.")])
    assert not is_quiet(outside)
