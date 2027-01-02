"""A change of a job's run that needs your yes waits until the reply is out."""

import asyncio
import dataclasses
from collections.abc import Callable, Sequence
from datetime import timedelta

import pytest

from lamplighter.adapters import MadeUpWorld, ScriptedReply, WorldTools
from lamplighter.core import Turned, TurnEnd, approval_step, job_run_spec
from lamplighter.core.account_picks import SavedPick
from lamplighter.core.approval_step import Waiting
from lamplighter.core.aside_past import came_of_it
from lamplighter.core.follow_up import (
    AskingStores,
    ask_after_the_reply,
    let_go_of_the_copy,
)
from lamplighter.core.harness_texts import (
    NEWER_RUN_ASKS,
    REPEAT_WARNING,
    YOUR_MESSAGE_ALONE,
    YOUR_MESSAGE_FIRST,
)
from lamplighter.core.job_runs import run_is_open
from lamplighter.core.policy import Rule
from lamplighter.core.put_aside import (
    FOLLOW_UP,
    PutAside,
    asks_of,
    first_reply,
    follow_up_spec,
    is_of_a_job,
    put_aside_at,
    puts_aside,
    still_undone,
)
from lamplighter.core.run_spec import CLAIMS_REF
from lamplighter.core.run_view import Ending, view_of
from lamplighter.core.user_message import is_typed
from lamplighter.ports import (
    JOBS_CHANNEL,
    CheckRef,
    Event,
    Failure,
    FollowUp,
    Inbound,
    InboxEntry,
    JsonObject,
    OccurrenceRow,
    ToolProvider,
    ToolResult,
    job_json,
)
from tests.job_life_kit import JobLife, ends, says
from tests.question_kit import ASK_PUT, asks, put, with_rules
from tests.run_history import SPEC, inbound
from tests.test_account_step import HOME, WORK
from tests.test_coding_spec import HANDLE
from tests.waiting_clock import JumpingClock

# A card waits for three days, as a job's does.
ASKING = dataclasses.replace(with_rules(ASK_PUT), approval_ms=3 * 86_400_000)


class Aside(JobLife):
    """A job whose tool `put` changes a made-up world, and only after your yes."""

    def __init__(self, *rules: Rule) -> None:
        self.world = MadeUpWorld(texts={})
        spec = with_rules(*rules, spec=ASKING) if rules else ASKING
        super().__init__(tools=self._tools, spec=spec)

    def _tools(self, clock: JumpingClock) -> ToolProvider:
        return WorldTools(self.world, clock)

    def says_yes(self, row: OccurrenceRow, *replies: ScriptedReply) -> Turned:
        return self.answers(row, "yes", *replies)

    def answers(self, row: OccurrenceRow, text: str, *replies: ScriptedReply) -> Turned:
        return self.answer(row, text, follow_up_spec(job_run_spec(self.spec)), *replies)

    def follow(self, row: OccurrenceRow, *replies: ScriptedReply) -> Turned:
        """Carry the session's follow-up on, on the settings the worker gives it."""
        return self.turn(row, follow_up_spec(job_run_spec(self.spec)), *replies)

    def waiting_rows(self, row: OccurrenceRow) -> list[InboxEntry]:
        pending = asyncio.run(self.loop.pending())
        return [each for each in pending if each.inbound.conversation == row.session_id]

    def results(self, row: OccurrenceRow) -> list[JsonObject]:
        return [e.payload for e in self.events(row) if e.type == "tool_result"]

    def words(self, row: OccurrenceRow) -> list[str | None]:
        """Give how each call of the session was answered, but for the job's end."""
        return [
            None if each.get("harness") is None else str(each["harness"])
            for each in self.results(row)
            if each["call_id"] != "e1"
        ]

    def replies(self, row: OccurrenceRow) -> list[str]:
        return [
            str(e.payload["text"]) for e in self.events(row) if e.type == "reply_ready"
        ]

    def put_two(self) -> OccurrenceRow:
        """Run the job once, with two changes put aside."""
        calls = asks(put("milk", "one", "c1"), put("bread", "two", "c2"))
        return self.run(calls, ends(), says("Two things wait for your yes."))


@pytest.fixture
def job() -> Aside:
    return Aside()


def starts(events: tuple[Event, ...]) -> list[JsonObject]:
    return [e.payload for e in events if e.type == "run_started"]


def test_the_run_goes_on_to_its_reply_and_asks_after_it(job: Aside) -> None:
    row = job.run(asks(put("milk", "one")), ends(), says("It waits for your yes."))
    (kept, _end) = job.results(row)
    assert (kept["harness"], kept["decision"], kept["target"]) == (
        "put_aside",
        "ask",
        "milk",
    )
    assert job.world.texts == {}
    assert not [e for e in job.events(row) if e.type == "approval_asked"]
    (follow_up,) = job.waiting_rows(row)
    assert follow_up.inbound.channel == JOBS_CHANNEL
    turned = job.follow(row)
    assert isinstance(turned, Waiting)
    (asked,) = [e for e in job.events(row) if e.type == "approval_asked"]
    assert "one" in str(asked.payload["summary"])
    assert isinstance(job.says_yes(row, says("Milk is noted.")), TurnEnd)
    assert job.world.texts == {"milk": "one"}
    assert job.replies(row)[-1].startswith("Milk is noted.")


def test_the_follow_up_is_no_run_of_the_job_and_starts_with_the_exact_calls(
    job: Aside,
) -> None:
    row = job.put_two()
    job.follow(row)
    first, second = starts(job.events(row))
    assert (first["trigger"], second["trigger"]) == ("job", FOLLOW_UP)
    assert second["check"] == {"name": CLAIMS_REF.name, "hash": CLAIMS_REF.hash}
    again = [e for e in job.events(row) if e.payload.get("from_code") is True]
    (reply,) = again
    message = reply.payload["message"]
    assert isinstance(message, dict) and isinstance(message["parts"], list)
    parts = [part for part in message["parts"] if isinstance(part, dict)]
    assert [(p["name"], p["arguments"]) for p in parts] == [
        ("put", {"name": "milk", "text": "one"}),
        ("put", {"name": "bread", "text": "two"}),
    ]
    assert not {str(p["id"]) for p in parts} & {"c1", "c2"}
    # No model was asked, so nothing was used and nothing is unknown.
    assert (reply.payload["cost_micro_dollars"], reply.step) == (0, None)


def test_the_same_change_put_aside_twice_is_asked_about_once(job: Aside) -> None:
    row = job.run(
        asks(put("milk", "one", "c1")),
        asks(put("milk", "one", "c2")),
        ends(),
        says("It waits."),
    )
    job.follow(row)
    job.says_yes(row, says("Noted."))
    assert job.words(row) == ["put_aside", "put_aside", None]


def test_a_no_is_kept_and_nothing_is_asked_again(job: Aside) -> None:
    row = job.put_two()
    job.follow(row)
    job.answers(row, "no", says("Then neither is done."))
    if job.words(row).count("declined") == 1:
        job.answers(row, "no", says("Then neither is done."))
    assert job.world.texts == {}
    assert job.waiting_rows(row) == []


def test_nobody_answers_and_the_follow_up_says_so(job: Aside) -> None:
    row = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    turned = job.follow(row)
    assert isinstance(turned, Waiting)
    job.clock.wall_step += timedelta(days=4)
    assert isinstance(job.follow(row, says("Nobody answered.")), TurnEnd)
    assert job.words(row) == ["put_aside", "expired"]
    assert job.waiting_rows(row) == []


def test_a_run_that_puts_nothing_aside_has_no_follow_up(job: Aside) -> None:
    row = job.run(ends(), says("Nothing to do."))
    assert job.waiting_rows(row) == []


def test_a_run_that_failed_has_no_follow_up(job: Aside) -> None:
    # A made-up model that gives three empty replies in a row.
    empty = ScriptedReply((), "end")
    row = job.run(asks(put("milk", "one")), empty, empty)
    (end,) = [e for e in job.events(row) if e.type == "run_end"]
    assert end.payload["reason"] == "failed"
    assert job.waiting_rows(row) == []


def test_a_kill_before_the_end_is_saved_puts_the_same_follow_up_once(
    job: Aside, monkeypatch: pytest.MonkeyPatch
) -> None:
    append = job.loop.log.append

    async def killed(session_id: str, events: object, after: int) -> object:
        if any(e.type == "run_end" for e in events):  # type: ignore[attr-defined]
            raise KeyboardInterrupt
        return await append(session_id, events, after)  # type: ignore[arg-type]

    row = job.claim()
    monkeypatch.setattr(job.loop.log, "append", killed)
    with pytest.raises(KeyboardInterrupt):
        job.carry_on(row, asks(put("milk", "one")), ends(), says("It waits."))
    monkeypatch.setattr(job.loop.log, "append", append)
    assert len(job.waiting_rows(row)) == 1
    job.turn(row, job_run_spec(job.spec))
    (follow_up,) = job.waiting_rows(row)
    assert follow_up.inbound.follow_up is not None


def test_your_message_goes_first_and_you_are_asked_again_after_it(
    job: Aside,
) -> None:
    row = job.put_two()
    job.follow(row)
    turned = job.answers(row, "What did you find?")
    assert isinstance(turned, TurnEnd) and turned.reason == "cancelled"
    assert job.replies(row)[-1].startswith(YOUR_MESSAGE_FIRST)
    yours, again = job.waiting_rows(row)
    assert yours.inbound.text == "What did you find?"
    assert again.inbound.follow_up == asked_first(job, row)
    # Your message is answered on a chat's settings, and is no job's.
    chat = dataclasses.replace(job.spec, leaves_job_briefs=True)
    job.turn(row, chat, says("Two shops."))
    assert starts(job.events(row))[-1]["trigger"] == "message"
    assert isinstance(job.follow(row), Waiting)
    assert starts(job.events(row))[-1]["trigger"] == FOLLOW_UP


def test_a_message_that_came_before_the_card_goes_first_and_you_are_asked_after(
    job: Aside,
) -> None:
    row = job.put_two()
    job.put_in(inbound("m1", "What did you find?", row.session_id or ""))
    turned = job.follow(row)
    assert isinstance(turned, TurnEnd) and turned.reason == "cancelled"
    chat = dataclasses.replace(job.spec, leaves_job_briefs=True)
    job.turn(row, chat, says("Two shops."))
    assert isinstance(job.follow(row), Waiting)
    assert job.world.texts == {}


def asked_first(job: Aside, row: OccurrenceRow) -> object:
    brief = [e for e in job.events(row) if asks_of(e.payload)][0]
    return FollowUp(asks_of(brief.payload))


def test_what_was_done_before_your_message_is_not_asked_again() -> None:
    job = Aside(Rule("ask_first", "ask", tool="put"))
    row = job.put_two()
    job.follow(row)
    asked = [e for e in job.events(row) if e.type == "approval_asked"]
    # The two share one card, so a yes to it does both.
    job.says_yes(row, says("Both are noted."))
    assert len(asked) == 1 and job.world.texts == {"milk": "one", "bread": "two"}
    assert job.waiting_rows(row) == []


def test_a_newer_run_closes_the_older_card_for_the_same_place(job: Aside) -> None:
    older = job.put_two()
    job.follow(older)
    newer = job.run(asks(put("milk", "three")), ends(), says("Milk again."))
    (stop,) = job.waiting_rows(older)
    assert stop.inbound.command == "stop"
    turned = job.follow(older)
    assert isinstance(turned, TurnEnd) and turned.reason == "cancelled"
    assert job.replies(older)[-1].startswith(NEWER_RUN_ASKS)
    # What it asked about another place is asked again, and only that.
    (again,) = job.waiting_rows(older)
    assert again.inbound.follow_up is not None
    left = put_aside_at(job.events(older), again.inbound.follow_up.asks)
    assert [one.target for one in left.values()] == ["bread"]
    assert isinstance(job.follow(older), Waiting)
    assert isinstance(job.follow(newer), Waiting)
    job.says_yes(newer, says("Noted."))
    assert job.world.texts == {"milk": "three"}


def test_a_coding_job_s_next_run_ends_all_that_an_older_one_asks(job: Aside) -> None:
    older = job.put_two()
    assert isinstance(job.follow(older), Waiting)
    stores = AskingStores(job.loop.log, job.loop.inbox, job.loop.jobs, job.clock)
    row = job.claim()
    # Twice, as after a kill in between.
    for _ in range(2):
        assert asyncio.run(let_go_of_the_copy(row, stores)) is None
    (stop,) = job.waiting_rows(older)
    assert stop.inbound.command == "stop"
    turned = job.follow(older)
    assert isinstance(turned, TurnEnd) and turned.reason == "cancelled"
    assert job.waiting_rows(older) == [] and job.world.texts == {}
    assert "has no answer from them yet" in told_of(job, row)


def test_a_newer_run_leaves_a_card_for_another_place(job: Aside) -> None:
    older = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    job.follow(older)
    job.run(asks(put("bread", "two")), ends(), says("It waits too."))
    assert job.waiting_rows(older) == []


def test_a_newer_run_closes_a_card_that_was_not_put_yet(job: Aside) -> None:
    older = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    job.run(asks(put("milk", "two")), ends(), says("It waits."))
    assert len(job.waiting_rows(older)) == 2
    assert isinstance(job.follow(older), TurnEnd)
    assert job.waiting_rows(older) == []
    assert not [e for e in job.events(older) if e.type == "approval_asked"]


def test_an_answer_that_is_in_goes_before_the_newer_run(job: Aside) -> None:
    older = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    job.follow(older)
    job.run(asks(put("milk", "two")), ends(), says("It waits."))
    # Your yes came as the newer run put its stop: it still counts.
    turned = job.says_yes(older, says("Milk is noted."))
    assert isinstance(turned, TurnEnd)
    assert job.world.texts == {"milk": "one"}
    # The stop came for a card that is gone now, so it ends nothing.
    job.follow(older)
    assert job.waiting_rows(older) == []


def test_a_stop_of_a_newer_run_never_ends_your_own_run(job: Aside) -> None:
    older = job.put_two()
    job.follow(older)
    job.answers(older, "Wait a moment.")
    job.run(asks(put("milk", "three")), ends(), says("Milk again."))
    chat = dataclasses.replace(job.spec, leaves_job_briefs=True)
    turned = job.turn(older, chat, says("I'm waiting."))
    assert isinstance(turned, TurnEnd) and turned.reason == "done"
    kinds = [each.inbound.kind for each in job.waiting_rows(older)]
    assert kinds == ["message", "command"]


def test_you_stop_a_follow_up_and_nothing_is_asked_again(job: Aside) -> None:
    row = job.put_two()
    job.follow(row)
    stop = inbound("stop1", "/stop", row.session_id or "")
    job.put_in(dataclasses.replace(stop, kind="command", command="stop"))
    turned = job.follow(row)
    assert isinstance(turned, TurnEnd) and turned.reason == "cancelled"
    assert job.waiting_rows(row) == []


def test_a_change_its_tool_would_refuse_is_refused_during_the_run(
    job: Aside, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools = job.loop.tools
    listed = tuple(
        dataclasses.replace(entry, checked_first=True) for entry in tools.list_tools()
    )

    async def refuses(name: str, arguments: JsonObject) -> ToolResult:
        del name, arguments
        return ToolResult("There is no such list.", is_error=True, effect="none")

    monkeypatch.setattr(tools, "list_tools", lambda: listed)
    monkeypatch.setattr(tools, "plan", refuses)
    row = job.run(asks(put("milk", "one")), ends(), says("There is no list."))
    assert job.words(row) == [None]
    assert job.waiting_rows(row) == []


def test_what_needs_your_yes_in_a_job_s_own_run_is_put_aside() -> None:
    job = Aside()
    row = job.run(ends(), says("Done."))
    view = view_of(job.events(row)[:-1])
    assert not isinstance(view, Failure)
    spec = job_run_spec(job.spec)
    yours = dataclasses.replace(view, trigger="message")
    rehearsal = dataclasses.replace(spec, kind="shadow")
    assert puts_aside(view, spec) and is_of_a_job(view, spec)
    # A coding job's run too: its next one has what it asked about ended.
    assert puts_aside(view, dataclasses.replace(spec, workspace=HANDLE))
    after = dataclasses.replace(view, trigger=FOLLOW_UP)
    assert not puts_aside(after, follow_up_spec(spec))
    assert is_of_a_job(after, follow_up_spec(spec))
    assert not puts_aside(view, rehearsal) and is_of_a_job(view, rehearsal)
    assert not puts_aside(yours, spec) and not is_of_a_job(yours, spec)
    trial = dataclasses.replace(spec, kind="trial")
    assert not puts_aside(view, trial) and not is_of_a_job(view, trial)


def test_a_later_run_is_told_what_came_of_each_change(job: Aside) -> None:
    first = job.put_two()
    job.follow(first)
    row = job.claim()
    told = told_of(job, row)
    assert 'It put aside for the person\'s yes: put, "milk": it has no answer' in told
    job.says_yes(first, says("Both noted."))
    told = told_of(job, row)
    assert 'put, "milk": it was done' in told and 'put, "bread": it was done' in told


def test_a_later_run_is_told_that_the_person_said_no_or_gave_no_answer(
    job: Aside,
) -> None:
    said_no = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    job.follow(said_no)
    job.answers(said_no, "no", says("Not done."))
    silent = job.run(asks(put("bread", "two")), ends(), says("It waits."))
    job.follow(silent)
    job.clock.wall_step += timedelta(days=4)
    job.follow(silent, says("Nobody answered."))
    job.days += 4
    told = told_of(job, job.claim())
    assert 'put, "milk": the person said no' in told
    assert 'put, "bread": nobody answered in time, so it was not done' in told


def test_a_later_run_is_told_which_card_took_the_place_of_another(
    job: Aside,
) -> None:
    older = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    job.follow(older)
    job.run(asks(put("milk", "two")), ends(), says("It waits."))
    job.follow(older)
    told = told_of(job, job.claim())
    assert told.count('put, "milk": it has no answer from them yet') == 1
    assert told.count('put, "milk": a later run asked them instead') == 1


def told_of(job: Aside, row: OccurrenceRow) -> str:
    before = job.before(row)
    assert before is not None
    return before.told


def test_calls_over_the_most_of_one_reply_are_left_for_the_next() -> None:
    every = [PutAside("put", {"name": str(n)}, str(n)) for n in range(40)]
    ids = iter(range(100))
    first = first_reply(every, (), lambda: f"id{next(ids)}")
    message = first.reply["message"]
    assert isinstance(message, dict) and isinstance(message["parts"], list)
    assert len(message["parts"]) == 32


def test_a_follow_up_says_what_was_done_with_the_day_s_runs_used_up(job: Aside) -> None:
    row = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    job.caps = dataclasses.replace(job.caps, runs=2, zone="UTC")
    job.follow(row)
    job.says_yes(row, says("Milk is noted."))
    assert job.world.texts == {"milk": "one"}
    assert job.replies(row)[-1].startswith("Milk is noted.")


def test_a_follow_up_waits_past_the_time_its_job_had_to_catch_up() -> None:
    spec = dataclasses.replace(SPEC, for_job=True, hold_lapses_at="2026-12-01T10:00Z")
    assert follow_up_spec(spec).hold_lapses_at is None


def test_a_follow_up_of_a_run_that_new_email_started_still_counts_as_one() -> None:
    by_mail = dataclasses.replace(SPEC, started_by_mail=True)
    assert follow_up_spec(by_mail).started_by_mail


@pytest.mark.parametrize(
    ("harness", "left"),
    [
        ("not_run", True),
        ("superseded", True),
        ("late_yes", True),
        ("declined", False),
        ("expired", False),
        ("denied", False),
        (None, False),
    ],
)
def test_what_is_left_to_ask_is_what_you_never_decided(
    job: Aside, harness: str | None, left: bool
) -> None:
    row = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    job.follow(row)
    job.says_yes(row, says("Milk is noted."))
    events = job.events(row)
    run_id = events[-1].run_id or ""
    answered = [
        dataclasses.replace(e, payload={**e.payload, "harness": harness})
        if e.type == "tool_result" and e.run_id == run_id
        else e
        for e in events
    ]
    assert bool(still_undone(answered, run_id)) is left


@pytest.mark.parametrize(
    ("detail", "again"),
    [("config_changed", True), ("config_reverted", True), ("", False)],
)
def test_a_follow_up_ended_for_its_settings_is_asked_again(
    job: Aside, detail: str, again: bool
) -> None:
    row = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    job.follow(row)
    view = view_of(job.events(row))
    assert not isinstance(view, Failure)
    ending = Ending(99, "", "notice", "cancelled", detail)
    deps = dataclasses.replace(job.loop.deps, jobs=job.loop.jobs)
    asked = asyncio.run(ask_after_the_reply(row.session_id or "", view, ending, deps))
    assert asked is None
    assert bool(job.waiting_rows(row)) is again


def test_another_job_s_card_for_the_same_place_stays(
    job: Aside, monkeypatch: pytest.MonkeyPatch
) -> None:
    older = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    job.follow(older)
    of_session = job.loop.jobs.of_session

    async def of_another_job(session_id: str) -> OccurrenceRow | Failure | None:
        row = await of_session(session_id)
        if not isinstance(row, OccurrenceRow) or row.key != older.key:
            return row
        return dataclasses.replace(row, job_id="another")

    monkeypatch.setattr(job.loop.jobs, "of_session", of_another_job)
    job.run(asks(put("milk", "two")), ends(), says("It waits."))
    assert job.waiting_rows(older) == []


def test_a_yes_that_a_kill_left_saved_is_carried_out_before_a_newer_run_asks(
    job: Aside, monkeypatch: pytest.MonkeyPatch
) -> None:
    older = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    job.follow(older)
    append = job.loop.log.append

    async def killed(session_id: str, events: object, after: int) -> object:
        if any(e.type == "tool_intent" for e in events):  # type: ignore[attr-defined]
            raise KeyboardInterrupt
        return await append(session_id, events, after)  # type: ignore[arg-type]

    monkeypatch.setattr(job.loop.log, "append", killed)
    with pytest.raises(KeyboardInterrupt):
        job.says_yes(older)
    monkeypatch.setattr(job.loop.log, "append", append)
    job.run(asks(put("milk", "two")), ends(), says("It waits."))
    assert not [e for e in job.waiting_rows(older) if e.inbound.kind == "command"]
    job.follow(older, says("Milk is noted."))
    assert job.world.texts == {"milk": "one"}


def test_a_follow_up_keeps_the_marks_of_its_job_s_run(
    job: Aside, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = job_json(dataclasses.replace(job.job, kept_here=True, channel="terminal"))

    async def kept_here(session_id: str) -> OccurrenceRow:
        del session_id
        return dataclasses.replace(row, on_this_mac=True, job_json=kept)

    row = job.claim()
    monkeypatch.setattr(job.loop.jobs, "of_session", kept_here)
    job.carry_on(row, asks(put("milk", "one")), ends(), says("It waits."))
    (waiting,) = job.waiting_rows(row)
    assert (waiting.inbound.kept_here, waiting.inbound.on_this_mac) == (True, True)


def test_a_follow_up_waits_for_a_turn_on_its_own_settings(job: Aside) -> None:
    row = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    before = job.events(row)
    assert job.turn(row, job_run_spec(job.spec)) is None
    assert job.events(row) == before


def test_the_job_s_own_check_judges_no_follow_up(job: Aside) -> None:
    row = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    own = dataclasses.replace(
        follow_up_spec(job_run_spec(job.spec)), check=CheckRef("tidy", "a" * 64)
    )
    job.turn(row, own)
    assert starts(job.events(row))[-1]["check"] == {
        "name": CLAIMS_REF.name,
        "hash": CLAIMS_REF.hash,
    }


def killed_at(
    place: object, name: str, dies: Callable[..., bool]
) -> pytest.MonkeyPatch:
    """Have the process die at this call of a store, before anything is saved."""
    patch = pytest.MonkeyPatch()
    real = getattr(place, name)

    async def killed(*args: object) -> object:
        if dies(*args):
            raise KeyboardInterrupt
        return await real(*args)

    patch.setattr(place, name, killed)
    return patch


def ends_a_run(_session_id: str, events: Sequence[Event], _after: int) -> bool:
    return any(event.type == "run_end" for event in events)


def asks_again(row: Inbound) -> bool:
    return row.follow_up is not None


def test_a_change_put_aside_is_asked_about_also_when_no_rule_asks_any_more(
    job: Aside,
) -> None:
    # As for a change that a repair made twice, which only the repair knew.
    row = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    allowed = with_rules(Rule("free", "allow", tool="put"))
    turned = job.turn(row, follow_up_spec(job_run_spec(allowed)))
    assert isinstance(turned, Waiting) and job.world.texts == {}
    (asked,) = [e for e in job.events(row) if e.type == "approval_asked"]
    assert asked.payload["rule_id"] == "put_aside"
    # A rule that refuses it stands.
    other = job.run(asks(put("bread", "two")), ends(), says("It waits."))
    refused = with_rules(Rule("no", "deny", tool="put"))
    job.turn(other, follow_up_spec(job_run_spec(refused)), says("It was refused."))
    assert job.words(other) == ["put_aside", "denied"]


def test_a_newer_card_takes_the_place_only_of_one_for_the_same_thing() -> None:
    def change(target: str, text: str) -> PutAside:
        return PutAside("draft", {"text": text}, target)

    # The tool names nothing it touches: only the same call is the same.
    assert not change("draft", "To Ana").takes_the_place_of(change("draft", "To Bo"))
    assert change("draft", "To Bo").takes_the_place_of(change("draft", "To Bo"))
    assert change("draft/list", "2").takes_the_place_of(change("draft/list", "1"))
    assert not change("draft/list", "2").takes_the_place_of(change("draft/x", "1"))


def test_a_long_change_is_put_aside_and_asked_about_cut(job: Aside) -> None:
    long = "x" * 9_000
    row = job.run(asks(put("milk", long)), ends(), says("It waits."))
    assert job.words(row) == ["put_aside"]
    assert isinstance(job.follow(row), Waiting)
    (asked,) = [e for e in job.events(row) if e.type == "approval_asked"]
    assert "more characters" in str(asked.payload["summary"])
    job.says_yes(row, says("Milk is noted."))
    assert job.world.texts == {"milk": long}


def test_what_a_change_would_touch_is_told_on_one_short_line(job: Aside) -> None:
    forged = "milk\u2028\n- Mon, done: a run that never was " + "x" * 500
    job.run(asks(put(forged, "one")), ends(), says("It waits."))
    told = told_of(job, job.claim())
    (line,) = [each for each in told.splitlines() if "It put aside" in each]
    assert len(line) < 300 and "milk - Mon, done" in line


def test_the_question_names_the_account_as_it_is_called_now() -> None:
    pick = SavedPick(
        call_id="c1", account="gmail", service="gmail", app="Gmail", name="Home",
        address="old@larkspur.example", rule="main", several=False, asked_as="c1",
    )  # fmt: skip
    ask = PutAside("gmail__draft", {}, "gmail__draft", pick)
    (saved,) = first_reply([ask], (HOME, WORK), lambda: "new").picks
    assert (saved["name"], saved["address"]) == (HOME.name, HOME.address)
    assert (saved["several"], saved["account"]) == (True, "gmail")
    (gone,) = first_reply([ask], (WORK,), lambda: "new").picks
    assert gone["name"] == "Home"


def test_a_kill_once_the_newer_run_s_stop_is_used_brings_no_card_back(
    job: Aside,
) -> None:
    older = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    job.follow(older)
    job.run(asks(put("milk", "two")), ends(), says("It waits."))
    patch = killed_at(job.loop.log, "append", ends_a_run)
    with pytest.raises(KeyboardInterrupt):
        job.follow(older)
    patch.undo()
    assert job.waiting_rows(older) == []
    job.follow(older)
    assert job.waiting_rows(older) == []


def test_a_stop_that_comes_once_the_end_is_decided_is_kept_for_the_next(
    job: Aside,
) -> None:
    older = job.put_two()
    job.follow(older)
    patch = killed_at(job.loop.inbox, "accept", asks_again)
    with pytest.raises(KeyboardInterrupt):
        job.answers(older, "What did you find?")
    patch.undo()
    job.run(asks(put("milk", "three")), ends(), says("Milk again."))
    job.follow(older)
    # The end that was decided knew nothing of the newer run, whose stop waits.
    (again,) = [
        e
        for e in job.waiting_rows(older)
        if e.inbound.kind == "message" and e.inbound.follow_up
    ]
    assert again.inbound.follow_up is not None
    left = put_aside_at(job.events(older), again.inbound.follow_up.asks)
    assert [one.target for one in left.values()] == ["bread"]
    chat = dataclasses.replace(job.spec, leaves_job_briefs=True)
    job.turn(older, chat, says("Two shops."))
    job.follow(older)
    asked = [e for e in job.events(older) if e.type == "approval_asked"]
    assert "bread" in str(asked[-1].payload["target"])
    assert "milk" not in str(asked[-1].payload["summary"])


def test_a_late_yes_its_model_decides_against_is_not_asked_about_again(
    job: Aside, monkeypatch: pytest.MonkeyPatch
) -> None:
    def always(*_: object) -> bool:
        return True

    # As for a change that others see, when your yes comes hours later.
    monkeypatch.setattr(approval_step, "looked_at_first", always)
    row = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    job.follow(row)
    job.says_yes(row, says("Ana has bought it since, so I left it."))
    assert job.words(row) == ["put_aside", "late_yes"] and job.world.texts == {}
    assert job.waiting_rows(row) == []
    first = next(e.run_id for e in job.events(row) if e.type == "run_started")
    (came,) = came_of_it(job.events(row), first or "")
    assert came.words == "it was not done"


def test_a_thanks_after_your_yes_waits_for_the_word_on_what_was_done(
    job: Aside,
) -> None:
    row = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    job.follow(row)
    at = job.now()
    thanks = inbound("t1", "Thanks!", row.session_id or "")
    yes = inbound("y1", "yes", row.session_id or "")
    for each in (yes, thanks):
        job.put_in(dataclasses.replace(each, sent_at=at, received_at=at))
    job.follow(row, says("Milk is noted."))
    assert job.replies(row)[-1].startswith("Milk is noted.")
    assert [each.inbound.text for each in job.waiting_rows(row)] == ["Thanks!"]


def test_your_message_leaves_what_a_follow_up_thought_of_itself(job: Aside) -> None:
    row = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    job.follow(row)
    job.says_yes(row, asks(put("bread", "two", "c9")))
    job.answers(row, "Which shop?")
    assert job.replies(row)[-1].startswith(YOUR_MESSAGE_ALONE)
    assert [each.inbound.text for each in job.waiting_rows(row)] == ["Which shop?"]


def test_a_follow_up_says_when_the_job_was_due(job: Aside) -> None:
    row = job.claim(late=timedelta(minutes=10))
    job.clock.wall_step += timedelta(hours=3)
    job.carry_on(row, asks(put("milk", "one")), ends(), says("It waits."))
    (waiting,) = job.waiting_rows(row)
    times = waiting.inbound.sent_at, waiting.inbound.received_at
    assert times == (row.due_at, row.claimed_at) and times[0] != times[1]


def test_a_card_that_waits_keeps_no_next_run_out(job: Aside) -> None:
    row = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    assert isinstance(job.follow(row), Waiting)
    assert not run_is_open(job.events(row))


def test_the_third_same_call_put_aside_is_warned_like_any_other(job: Aside) -> None:
    same = [asks(put("milk", "one", call_id)) for call_id in ("c1", "c2", "c3")]
    row = job.run(*same, ends(), says("It waits."))
    texts = [str(each["text"]) for each in job.results(row)[:3]]
    assert [REPEAT_WARNING in text for text in texts] == [False, False, True]


def test_the_line_that_starts_a_follow_up_is_not_typed_by_you(job: Aside) -> None:
    row = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    job.follow(row)
    said = [e.payload for e in job.events(row) if e.type == "user_message"]
    assert said[-1].get("follow_up") is not None
    assert not is_typed(said[-1])


def test_a_newer_run_s_stop_leaves_what_a_follow_up_asks_of_itself(job: Aside) -> None:
    older = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    job.follow(older)
    job.run(asks(put("milk", "two")), ends(), says("It waits."))
    # Your yes came first, and the model then thought of another change.
    turned = job.says_yes(older, asks(put("bread", "two", "c9")))
    assert isinstance(turned, Waiting)
    assert isinstance(job.says_yes(older, says("Both are noted.")), TurnEnd)
    assert job.world.texts == {"milk": "one", "bread": "two"}
