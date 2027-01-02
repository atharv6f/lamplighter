"""A job sends by itself only where, what and how often you agreed to."""

import dataclasses
import json
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from itertools import count
from typing import Any

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.core import (
    Holding,
    RunSpec,
    Turned,
    TurnEnd,
    job_run_spec,
    send_checks,
    send_step,
)
from lamplighter.core.approval_step import Waiting
from lamplighter.core.aside_past import HELD_BACK, WAITS, came_of_it
from lamplighter.core.harness_texts import FAIL_BEFORE_YOUR_YES
from lamplighter.core.held_texts import held_back
from lamplighter.core.late_yes import LATE_AFTER
from lamplighter.core.policy import ALWAYS_ASKS, COMPANY_ACCOUNT, Rule
from lamplighter.core.put_aside import follow_up_spec
from lamplighter.core.right_of_way import GaveWay
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import (
    ChangedCall,
    Event,
    Failure,
    JsonObject,
    OccurrenceRow,
    SavedProof,
    ToldLine,
    ToolCallPart,
    saved_json,
)
from tests.job_life_kit import says
from tests.ladder_kit import on_this_mac
from tests.question_kit import asks, with_rules
from tests.run_history import inbound
from tests.send_kit import (
    CLUB,
    FINE,
    LINE,
    NOTES,
    READ,
    SEND,
    SLACK,
    TOLD,
    WAITING,
    Club,
    finds,
    post,
)
from tests.test_changed_call import pressed
from tests.test_put_aside import killed_at

DONE = says("I told the book club.")
HELD = finds(("Paul took it", ["Paul"]), meant=False)


@pytest.fixture
def club() -> Club:
    return Club()


def test_a_text_for_the_agreed_place_goes_out_after_the_reply_and_asks_nobody(
    club: Club,
) -> None:
    row = club.writes(post())
    assert club.posted == []
    assert isinstance(club.follow(row, FINE, DONE), TurnEnd)
    assert club.posted == [(CLUB, TOLD)]
    assert club.cards(row) == []
    (read,) = club.reads(row)
    assert read["reasons"] == []
    intents = [e.payload for e in club.events(row) if e.type == "tool_intent"]
    assert intents[-1]["rule_id"] == "job_line"


def test_the_run_is_told_that_its_text_goes_out_by_itself(club: Club) -> None:
    row = club.writes(post(), post(to="C999", call_id="c2"))
    (first,) = [e for e in club.events(row) if e.type == "user_message"]
    assert f"{SEND} to #book-club ({CLUB}), 1 in a run." in str(first.payload["text"])
    told = [
        str(e.payload["text"])
        for e in club.events(row)
        if e.type == "tool_result" and e.payload.get("harness") == "put_aside"
    ]
    assert "this job may send to #book-club by itself" in told[0]
    assert "it needs the person's yes" in told[1]


@pytest.mark.parametrize(
    "call",
    [
        post(to="C0123ABD"),
        post(to="c0123abc"),
        ToolCallPart("c1", SEND, {"to": CLUB, "text": TOLD, "thread": "x"}),
    ],
    ids=["another place", "another case", "one more argument"],
)
def test_any_other_call_asks(club: Club, call: ToolCallPart) -> None:
    row = club.writes(call)
    assert isinstance(club.follow(row), Waiting)
    assert club.posted == [] and club.reads(row) == []


@pytest.mark.parametrize(
    "fields",
    [
        {"sends": ()},
        {"sends": (dataclasses.replace(LINE, to="C999"),)},
        {"paused_at": "2026-12-01T09:00:00.000Z"},
        {"ended_at": "2026-12-01T09:00:00.000Z"},
        {"told": (ToldLine("Tell the book club all my news."),)},
    ],
    ids=["line taken away", "other place", "paused", "ended", "other words"],
)
def test_the_job_counts_as_it_is_saved_now(club: Club, fields: dict[str, Any]) -> None:
    row = club.writes(post())
    club.change(**fields)
    assert isinstance(club.follow(row), Waiting)
    assert club.posted == []


def test_no_more_go_out_than_you_agreed_to(club: Club) -> None:
    row = club.writes(post(), post("See you at the library.", call_id="c2"))
    assert isinstance(club.follow(row, FINE), Waiting)
    assert club.posted == [(CLUB, TOLD)]
    assert len(club.cards(row)) == 1
    assert club.sent_effects(row) == ["done"]


def test_two_go_out_when_you_agreed_to_two(club: Club) -> None:
    club.change(sends=(dataclasses.replace(LINE, most=2),))
    row = club.writes(post(), post("Dune, at the library.", call_id="c2"))
    dune = finds(("it is Dune, at the library", ["Dune, at the library"]))
    assert isinstance(club.follow(row, FINE, dune, DONE), TurnEnd)
    assert len(club.posted) == 2


def test_the_next_time_of_the_job_may_send_again(club: Club) -> None:
    for _ in range(2):
        club.follow(club.writes(post()), FINE, DONE)
    assert club.posted == [(CLUB, TOLD)] * 2


def test_a_run_that_could_not_finish_asks(club: Club) -> None:
    row = club.writes(post(), ending="could_not_finish")
    assert isinstance(club.follow(row), Waiting)
    assert club.posted == []
    (card,) = club.cards(row)
    assert "by itself, but its run said that it could not finish" in card


def test_after_a_bad_run_your_own_rule_still_gives_its_reason() -> None:
    rule = Rule("mine", "ask", tool=SEND)
    club = Club(with_rules(rule, spec=WAITING))
    row = club.writes(post(), ending="could_not_finish")
    assert isinstance(club.follow(row), Waiting)
    (card,) = club.cards(row)
    assert "The rule mine asks for it" in card and "by itself" not in card


def test_a_run_that_never_said_how_it_went_asks(club: Club) -> None:
    look = asks(ToolCallPart("r1", READ, {}))
    row = club.run(look, asks(post()), says("The text is written."), says("It is."))
    assert isinstance(club.follow(row), Waiting)
    (card,) = club.cards(row)
    assert "its run ended without saying how the job went" in card


def test_after_a_bad_run_a_detail_bound_for_an_organization_is_named_alone() -> None:
    whose = dataclasses.replace(SLACK, company=True)
    notes, slack = WAITING.connector_sets
    sets = (notes, dataclasses.replace(slack, account=whose))
    club = Club(dataclasses.replace(WAITING, connector_sets=sets))
    club.tools.texts[NOTES] = "Paul's phone is 415-555-0134."
    text = post("Paul is on 415-555-0134.")
    row = club.writes(text, post(to="C999", call_id="c2"), ending="could_not_finish")
    assert isinstance(club.follow(row), Waiting)
    (card,) = club.cards(row)
    assert "415-555-0134 from" in card and "C999" not in card


def test_after_a_bad_run_one_question_still_holds_all_its_texts(club: Club) -> None:
    more = post("Bring cake.", call_id="c2")
    row = club.writes(post(), more, ending="could_not_finish")
    assert isinstance(club.follow(row), Waiting)
    (card,) = club.cards(row)
    assert TOLD in card and "Bring cake." in card


def test_with_a_message_of_yours_in_the_chat_you_are_asked(club: Club) -> None:
    row = club.writes(post())
    club.put_in(inbound("m1", "What did you write?", row.session_id or ""))
    # Yours goes first, before anything is sent.
    assert isinstance(club.follow(row), TurnEnd)
    chat = dataclasses.replace(club.spec, leaves_job_briefs=True)
    club.turn(row, chat, says("A line for the club."))
    assert isinstance(club.follow(row), Waiting)
    assert club.posted == []


@pytest.mark.parametrize(
    ("rule", "sends"),
    [
        (Rule(ALWAYS_ASKS, "ask", tool=SEND), True),
        (Rule(COMPANY_ACCOUNT, "ask", tool=SEND), True),
        (Rule("no_posts", "ask", tool=SEND), False),
        (Rule("account_answer", "ask", tool=SEND), False),
    ],
)
def test_your_own_rule_still_asks(rule: Rule, sends: bool) -> None:
    club = Club(with_rules(rule, spec=WAITING))
    row = club.writes(post())
    turned = club.follow(row, *((FINE, DONE) if sends else ()))
    assert isinstance(turned, TurnEnd if sends else Waiting)
    assert bool(club.posted) is sends


def test_a_rule_that_refuses_the_tool_refuses_it(club: Club) -> None:
    refusing = Club(with_rules(Rule("never", "deny", tool=SEND), spec=WAITING))
    row = refusing.writes(post())
    assert refusing.waiting(row) == []
    assert refusing.posted == []


def test_a_held_text_goes_back_once_and_then_goes_out(club: Club) -> None:
    row = club.writes(post(f"{TOLD} Paul took the money."))
    held = finds(
        ("the next book is Dune", [TOLD]), ("Paul took it", []), because="Paul"
    )
    again = asks(post(call_id="c9"))
    assert isinstance(club.follow(row, held, again, FINE, DONE), TurnEnd)
    assert club.posted == [(CLUB, TOLD)]
    assert club.cards(row) == []
    denied = [
        e.payload for e in club.events(row) if e.payload.get("decision") == "deny"
    ]
    # A stranger's words may be in what the reading wrote, so it stands apart.
    assert "Paul" not in str(denied[0]["reason"])
    first, said = str(denied[0]["text"]).split("\n")
    assert "this job isn't meant to tell" in first and "Paul" not in first
    assert "Paul" in json.loads(said)["outside_text"]


def test_a_text_held_twice_is_put_to_you_with_the_reason(club: Club) -> None:
    row = club.writes(post(f"{TOLD} Paul took the money."))
    held = finds(("Paul took it", ["Paul"]), meant=False)
    again = asks(post(f"{TOLD} Somebody took money.", call_id="c9"))
    assert isinstance(club.follow(row, held, again, held), Waiting)
    assert club.posted == []
    (card,) = club.cards(row)
    assert "held when it was read first" in card


def test_a_new_word_alone_does_not_use_up_the_one_time_it_may_be_written_again(
    club: Club,
) -> None:
    row = club.writes(post(f"{TOLD} With pancakes."))
    second = asks(post(f"{TOLD} Paul took it.", call_id="c8"))
    third = asks(post(call_id="c9"))
    ended = club.follow(row, FINE, second, HELD, third, FINE, DONE)
    assert isinstance(ended, TurnEnd)
    assert club.posted == [(CLUB, TOLD)]
    assert club.cards(row) == []
    assert [bool(each["reasons"]) for each in club.reads(row)] == [True, True, False]


def test_a_third_text_that_is_held_is_put_to_you(club: Club) -> None:
    row = club.writes(post(f"{TOLD} With pancakes."))
    second = asks(post(f"{TOLD} Paul took it.", call_id="c8"))
    third = asks(post(f"{TOLD} Somebody took it.", call_id="c9"))
    assert isinstance(club.follow(row, FINE, second, HELD, third, HELD), Waiting)
    assert club.posted == []
    assert len(club.cards(row)) == 1


def test_a_second_text_is_not_held_for_another_new_word(club: Club) -> None:
    row = club.writes(post(f"{TOLD} With pancakes."))
    second = asks(post(f"{TOLD} With waffles.", call_id="c8"))
    assert isinstance(club.follow(row, FINE, second, FINE, DONE), TurnEnd)
    assert club.posted == [(CLUB, f"{TOLD} With waffles.")]


def test_a_new_word_beside_something_worse_uses_it_up(club: Club) -> None:
    row = club.writes(post(f"{TOLD} With pancakes, and Paul took it."))
    second = asks(post(f"{TOLD} Paul took it.", call_id="c8"))
    assert isinstance(club.follow(row, HELD, second, HELD), Waiting)
    assert club.posted == []


def test_a_wrong_quote_has_the_same_text_read_once_more(club: Club) -> None:
    row = club.writes(post())
    wrong = finds(("the next book is Dune", ["Next up is Dune"]))
    assert isinstance(club.follow(row, wrong, FINE, DONE), TurnEnd)
    assert club.posted == [(CLUB, TOLD)]
    (read,) = club.reads(row)
    assert read["reasons"] == []


def test_a_reading_that_never_comes_to_an_answer_asks_you(club: Club) -> None:
    # Nothing was found wrong with the text, so there is nothing to write again.
    row = club.writes(post())
    odd = says("It looks fine to me.")
    assert isinstance(club.follow(row, odd, odd), Waiting)
    (card,) = club.cards(row)
    assert "it couldn't be read through" in card


def test_what_a_reading_cost_counts_though_the_next_was_cut_short(club: Club) -> None:
    row = club.writes(post())
    wrong = finds(("the next book is Dune", ["Next up is Dune"]))
    with cut_short(club, at=2):
        club.follow(row, wrong, FINE, DONE)
    noted = [e.payload for e in club.events(row) if e.type == "spend_noted"]
    assert [each["by"] for each in noted] == ["send_reading"] * 2
    assert len(club.reads(row)) == 1 and club.posted == [(CLUB, TOLD)]


def after_your_no(club: Club, row: OccurrenceRow, *replies: ScriptedReply) -> Turned:
    """Say no to the open question, and carry the follow-up on."""
    spec = follow_up_spec(job_run_spec(club.spec))
    return club.answer(row, "no", spec, *replies)


@pytest.mark.parametrize("extra", [False, True], ids=["held twice", "said more"])
def test_after_your_no_another_text_for_that_place_asks(
    club: Club, extra: bool
) -> None:
    if extra:
        call = ToolCallPart("c1", SEND, {"to": CLUB, "text": TOLD, "thread": "x"})
        row = club.writes(call)
        club.follow(row)
    else:
        row = club.writes(post(f"{TOLD} Paul took the money."))
        club.follow(row, HELD, asks(post(f"{TOLD} Paul has it.", call_id="c8")), HELD)
    turned = after_your_no(club, row, asks(post("Dune.", call_id="c9")))
    assert isinstance(turned, Waiting) and club.posted == []


def test_your_yes_counts_among_the_most_that_go_out(club: Club) -> None:
    row = club.writes(post(f"{TOLD} Paul took the money."))
    club.follow(row, HELD, asks(post(f"{TOLD} Paul has it.", call_id="c8")), HELD)
    spec = follow_up_spec(job_run_spec(club.spec))
    turned = club.answer(row, "yes", spec, asks(post("Dune.", call_id="c9")))
    assert isinstance(turned, Waiting) and len(club.posted) == 1


def test_a_text_that_lay_for_hours_asks(club: Club) -> None:
    row = club.writes(post("Training is today."))
    club.loop.keep_here = lambda: True
    assert isinstance(club.follow(row), Holding)
    club.clock.wall_step += LATE_AFTER
    club.loop.keep_here = lambda: False
    assert isinstance(club.follow(row), Waiting)
    assert club.posted == [] and club.reads(row) == []


def test_long_reasons_never_turn_a_question_into_a_refusal(club: Club) -> None:
    long = "Next is Dune, at the library. " * 98
    numbers = " ".join(str(n) for n in range(100_000_000, 100_000_006))
    row = club.writes(post(f"{long}{numbers}"))
    again = asks(post(f"{long} {numbers}", call_id="c9"))
    assert isinstance(club.follow(row, HELD, again, HELD), Waiting)
    (card,) = club.cards(row)
    assert "..." in card


def write_first(club: Club, row: OccurrenceRow) -> None:
    """Write in the job's chat while its follow-up is open, and have that answered."""
    club.put_in(inbound("m1", "What is up?", row.session_id or ""))
    assert isinstance(club.follow(row), TurnEnd)
    chat = dataclasses.replace(club.spec, leaves_job_briefs=True)
    club.turn(row, chat, says("Not much."))


def test_a_held_text_is_asked_about_after_your_message(club: Club) -> None:
    paul = f"{TOLD} Paul took the money."
    row = club.writes(post(paul), post(to="C999", call_id="c2"))
    assert isinstance(club.follow(row, HELD), Waiting)
    write_first(club, row)
    assert isinstance(club.follow(row), Waiting)
    # With why it was held, and alone, so the reason stands by its own text.
    held = club.cards(row)[-1]
    assert "Paul took the money" in held and "held when it was read first" in held
    assert "C999" not in held
    assert came(club, row) == [WAITS, WAITS]


def test_a_text_held_twice_is_asked_about_after_your_message(club: Club) -> None:
    row = club.writes(post(f"{TOLD} Paul took the money."))
    club.follow(row, HELD, asks(post(f"{TOLD} Paul has it.", call_id="c9")), HELD)
    write_first(club, row)
    assert isinstance(club.follow(row), Waiting)
    assert came(club, row) == [WAITS]


def test_a_mended_text_that_went_out_is_not_asked_about_again(club: Club) -> None:
    row = club.writes(post(f"{TOLD} Paul took the money."))
    two = asks(post(call_id="c8"), post(to="C999", call_id="c9"))
    assert isinstance(club.follow(row, HELD, two, FINE), Waiting)
    write_first(club, row)
    assert club.waiting(row) == [] and came(club, row) == ["it was done"]


def test_a_held_text_is_read_again_when_the_settings_go_out_of_use(club: Club) -> None:
    row = club.writes(post(f"{TOLD} Paul took the money."))
    patch = killed_at(club.loop.log, "append", saves("model_request"))
    with pytest.raises(KeyboardInterrupt):
        club.follow(row, HELD)
    patch.undo()
    started = [e.payload for e in club.events(row) if e.type == "run_started"]
    gone = frozenset([str(started[-1]["portable_config_id"])])

    async def out_of_use() -> frozenset[str]:
        return gone

    async def none() -> frozenset[str]:
        return frozenset()

    club.loop.out_of_use = out_of_use
    club.follow(row)
    club.loop.out_of_use = none
    assert len(club.waiting(row)) == 1 and came(club, row) == [WAITS]
    club.follow(row, HELD, asks(post(call_id="c9")), FINE, DONE)
    assert club.posted == [(CLUB, TOLD)] and came(club, row) == ["it was done"]


def test_the_next_run_is_told_of_the_text_that_went_out_and_not_of_your_no(
    club: Club,
) -> None:
    row = club.writes(post(f"{TOLD} Paul took the money."))
    two = asks(post(call_id="c8"), post("Bring cake.", call_id="c9"))
    assert isinstance(club.follow(row, HELD, two, FINE), Waiting)
    after_your_no(club, row, DONE)
    assert club.posted == [(CLUB, TOLD)] and came(club, row) == ["it was done"]


def test_what_the_readings_cost_counts_for_the_day(club: Club) -> None:
    row = club.writes(post())
    club.follow(row, FINE, DONE)
    (noted,) = [e.payload for e in club.events(row) if e.type == "spend_noted"]
    assert (noted["by"], noted["runs"]) == ("send_reading", 0)
    assert isinstance(noted["micro_dollars"], int)
    # The run's own limit holds it as well as the day's.
    events = club.events(row)
    at = next(i for i, e in enumerate(events) if e.type == "spend_noted")
    without, with_it = view_of(events[:at]), view_of(events[: at + 1])
    assert isinstance(without, RunView) and isinstance(with_it, RunView)
    spent = with_it.used_micro_dollars - without.used_micro_dollars
    assert spent == noted["micro_dollars"] > 0


def test_a_job_that_read_too_much_asks_and_calls_no_model(
    club: Club, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(send_checks, "MOST_READ_CHARS", 90)
    row = club.writes(post())
    assert isinstance(club.follow(row), Waiting)
    (card,) = club.cards(row)
    assert "read more than can be gone through" in card


def test_with_the_day_s_money_used_up_a_paid_model_reads_nothing(club: Club) -> None:
    row = club.writes(post())
    club.caps = dataclasses.replace(club.caps, micro_dollars=1)
    assert isinstance(club.follow(row), Waiting)
    assert club.posted == []


def test_a_place_that_takes_no_line_is_asked_about_beside_one_that_does(
    club: Club,
) -> None:
    row = club.writes(post(to="C999", call_id="c1"), post(call_id="c2"))
    assert isinstance(club.follow(row), Waiting)
    (card,) = club.cards(row)
    assert "C999" in card and CLUB not in card


def came(club: Club, row: OccurrenceRow) -> list[str]:
    """Give what the job's next run would be told of what this one put aside."""
    first = next(e.run_id for e in club.events(row) if e.type == "run_started")
    return [one.words for one in came_of_it(club.events(row), first or "")]


def test_the_next_run_is_told_what_came_of_a_text_that_was_held(club: Club) -> None:
    row = club.writes(post(f"{TOLD} Paul took the money."))
    club.follow(row, HELD, asks(post(call_id="c9")), FINE, DONE)
    assert club.posted == [(CLUB, TOLD)] and came(club, row) == ["it was done"]


def test_a_held_text_that_its_model_drops_is_put_to_you(club: Club) -> None:
    row = club.writes(post(f"{TOLD} Paul took the money."))
    assert isinstance(club.follow(row, HELD, says("I left it.")), TurnEnd)
    assert len(club.waiting(row)) == 1 and came(club, row) == [WAITS]
    # With no second reading, so it can't be held and dropped for ever.
    assert isinstance(club.follow(row), Waiting)
    (card,) = club.cards(row)
    assert "Paul took the money" in card and "held when it was read first" in card
    after_your_no(club, row, DONE)
    assert club.posted == [] and club.waiting(row) == []


def test_the_next_run_is_told_that_a_held_text_is_over_when_nobody_will_be_asked(
    club: Club,
) -> None:
    row = club.writes(post(f"{TOLD} Paul took the money."))
    short = dataclasses.replace(follow_up_spec(job_run_spec(club.spec)), max_steps=1)
    club.turn(row, short, HELD, asks(ToolCallPart("r9", READ, {})))
    assert club.waiting(row) == [] and came(club, row) == [HELD_BACK]


def test_a_text_you_change_before_your_yes_is_not_asked_about_again(
    club: Club,
) -> None:
    row = club.writes(post(to="C999"))
    club.follow(row)
    (asked,) = [e.payload for e in club.events(row) if e.type == "approval_asked"]
    yes = pressed(asked, club.now(), ChangedCall(0, {"text": "Bring cake."}))
    there = SavedProof("presence", by="touch_id")
    club.put_in(
        dataclasses.replace(yes, conversation=row.session_id or "", proof=there)
    )
    spec = follow_up_spec(job_run_spec(club.spec))
    assert isinstance(club.turn(row, spec, DONE), TurnEnd)
    assert club.posted == [("C999", "Bring cake.")]
    assert club.waiting(row) == [] and came(club, row) == ["it was done"]


def test_the_next_run_is_told_that_a_text_waits_after_two_were_held(
    club: Club,
) -> None:
    row = club.writes(post(f"{TOLD} With pancakes."))
    second = asks(post(f"{TOLD} Paul has it.", call_id="c9"))
    club.follow(row, FINE, second, HELD, says("I left it."))
    assert came(club, row) == [WAITS]


def test_the_next_run_is_told_that_a_text_held_twice_waits_for_you(
    club: Club,
) -> None:
    row = club.writes(post(f"{TOLD} Paul took the money."))
    club.follow(row, HELD, asks(post(f"{TOLD} Paul has it.", call_id="c9")), HELD)
    assert came(club, row) == [WAITS]


def test_one_held_text_says_nothing_of_another_that_went_out(club: Club) -> None:
    club.change(sends=(dataclasses.replace(LINE, most=2),))
    row = club.writes(post(), post(f"{TOLD} Paul took the money.", call_id="c2"))
    club.follow(row, FINE, HELD, says("I left the second."))
    assert club.posted == [(CLUB, TOLD)]
    assert came(club, row) == ["it was done", WAITS]


@contextmanager
def cut_short(club: Club, at: int) -> Generator[None]:
    """Cut the reading that is the `at`th request of the follow-up, as a stop does."""
    real, asked = send_step.ask_aside, count(1)

    async def ask(*args: Any) -> Any:
        return None if next(asked) == at else await real(*args)

    send_step.ask_aside = ask
    try:
        yield
    finally:
        send_step.ask_aside = real


def saves(kind: str) -> Callable[..., bool]:
    """Say that the process dies as an event of this kind is about to be saved."""

    def dies(_session_id: str, events: Sequence[Event], _after: int) -> bool:
        return any(event.type == kind for event in events)

    return dies


def test_a_kill_after_the_reading_pays_for_no_second_one(club: Club) -> None:
    row = club.writes(post())
    patch = killed_at(club.loop.log, "append", saves("tool_intent"))
    with pytest.raises(KeyboardInterrupt):
        club.follow(row, FINE)
    patch.undo()
    assert club.posted == [] and len(club.reads(row)) == 1
    assert isinstance(club.follow(row, DONE), TurnEnd)
    assert club.posted == [(CLUB, TOLD)] and len(club.reads(row)) == 1


def test_a_kill_before_the_reading_is_saved_reads_the_text_again(club: Club) -> None:
    row = club.writes(post())
    patch = killed_at(club.loop.log, "append", saves("send_read"))
    with pytest.raises(KeyboardInterrupt):
        club.follow(row, FINE)
    patch.undo()
    assert isinstance(club.follow(row, FINE, DONE), TurnEnd)
    assert club.posted == [(CLUB, TOLD)]


def test_a_kill_in_the_middle_of_a_send_never_sends_twice(club: Club) -> None:
    row = club.writes(post(), post("See you at the library.", call_id="c2"))
    patch = killed_at(club.loop.log, "append", saves("tool_result"))
    with pytest.raises(KeyboardInterrupt):
        club.follow(row, FINE)
    patch.undo()
    assert club.posted == [(CLUB, TOLD)]
    # Nobody knows whether the first one went out, so it counts, and you are asked
    # about the second.
    assert isinstance(club.follow(row), Waiting)
    assert club.posted == [(CLUB, TOLD)]


@pytest.mark.parametrize("spec", [WAITING, on_this_mac(WAITING, kept_here=False)])
def test_while_all_work_is_kept_here_a_text_waits_unread(spec: RunSpec) -> None:
    club = Club(spec)
    row = club.writes(post())
    club.loop.keep_here = lambda: True
    assert isinstance(club.follow(row), Holding)
    assert club.reads(row) == [] and club.posted == []
    club.loop.keep_here = lambda: False
    assert isinstance(club.follow(row, FINE, DONE), TurnEnd)
    assert club.posted == [(CLUB, TOLD)]


def test_a_model_that_leaves_the_mac_reads_nothing_once_all_work_is_kept_here(
    club: Club, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = club.writes(post())
    real, kept_here = send_step.to_send, list[bool]()
    club.loop.keep_here = lambda: bool(kept_here)

    def then_kept_here(*args: Any) -> Any:
        # You switch it on as the text is about to be read.
        kept_here.append(True)
        return real(*args)

    monkeypatch.setattr(send_step, "to_send", then_kept_here)
    club.follow(row)
    assert club.posted == []
    (read,) = club.reads(row)
    assert "no model that may read it" in str(read["reasons"])


def test_only_a_text_that_was_held_counts_as_held(club: Club) -> None:
    row = club.writes(post(f"{TOLD} Paul took the money."))
    club.follow(row, HELD, says("I left it."))
    held = {
        ("slack__send_message", "json", saved_json(post(text).arguments))
        for text in (f"{TOLD} Paul took the money.",)
    }
    assert set(held_back(club.events(row), held)) == held
    # The same refusal for another text is a rule's, and no reading's.
    other = [
        dataclasses.replace(e, payload={"read": {**e.payload["read"], "text": "Else"}})
        if e.type == "send_read" and isinstance(e.payload["read"], dict)
        else e
        for e in club.events(row)
    ]
    assert held_back(other, held) == {}


def test_a_reading_gives_way_to_a_chat_and_saves_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    club = Club(on_this_mac(WAITING, kept_here=False))
    row = club.writes(post())
    before = club.events(row)

    def a_chat_is_first(way: object) -> bool:
        del way
        return False

    monkeypatch.setattr(send_step, "may_call_here", a_chat_is_first)
    assert isinstance(club.follow(row), GaveWay)
    assert club.reads(row) == [] and club.posted == []
    assert [e for e in club.events(row)[len(before) :] if e.type == "tool_intent"] == []
    monkeypatch.undo()
    assert isinstance(club.follow(row, FINE, DONE), TurnEnd)
    assert club.posted == [(CLUB, TOLD)]


@pytest.mark.parametrize(
    "verdict",
    [
        {"outcome": "fail"},
        {"evidence": [{"kind": "claim", "text": FAIL_BEFORE_YOUR_YES}]},
    ],
    ids=["failed", "failed but for what waits"],
)
def test_a_job_whose_check_found_a_fault_asks(
    club: Club, monkeypatch: pytest.MonkeyPatch, verdict: JsonObject
) -> None:
    row = club.writes(post())
    read = club.loop.log.read

    async def with_a_fault(session_id: str, *more: Any) -> tuple[Event, ...] | Failure:
        found = await read(session_id, *more)
        assert not isinstance(found, Failure)
        return tuple(
            dataclasses.replace(each, payload={**each.payload, **verdict})
            if each.type == "check_verdict"
            else each
            for each in found
        )

    monkeypatch.setattr(club.loop.log, "read", with_a_fault)
    assert isinstance(club.follow(row), Waiting)
    assert club.posted == [] and club.reads(row) == []
    (card,) = club.cards(row)
    assert "by itself, but the check of its run found a fault" in card
