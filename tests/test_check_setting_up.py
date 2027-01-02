"""The `set_up_check` tool: its card, its Start, and what it refuses."""

import asyncio
import dataclasses
import json
from pathlib import Path

import pytest

from lamplighter.app.check_asked import END_PASSED, NO_TIMES, ONE_SOURCE
from lamplighter.app.check_setting_up import (
    ASK_FIRST,
    ID_USED,
    NO_ZONE,
    NOT_HERE,
    SET_UP_CHECK,
    CheckSetups,
    may_live_in,
    new_id,
)
from lamplighter.core import asking_run_spec
from lamplighter.core.arguments_check import unsupported
from lamplighter.core.asking import ASK_YOU
from lamplighter.core.link.proposed_job import proposed_job
from lamplighter.core.strange_letters import STRANGE_LETTERS
from lamplighter.ports import (
    AtTimes,
    JobPut,
    JsonObject,
    JsonValue,
    OnEmail,
    Plan,
    ToolResult,
    Topic,
    Until,
    Watched,
    job_hash,
    job_json,
)
from tests.check_desk import (
    LEASE,
    PAGE,
    PASSPORTS,
    ROSA,
    SEARCH,
    CheckDesk,
    calls,
)
from tests.memory_kit import YOU
from tests.question_kit import DONE
from tests.run_history import SPEC
from tests.sqlite.helpers import AT
from tests.test_transcript import event
from tests.watch_kit import CHAT, check_job

SAID = (
    "Reads email from Rosa and the building office. Tells you about the lease, right"
    " away. At night: only if it's due the next day."
)


@pytest.fixture
def desk(tmp_path: Path) -> CheckDesk:
    return CheckDesk(tmp_path)


def mail_from(*senders: JsonValue) -> JsonObject:
    return {"account": "gmail", "senders": list(senders)}


def refusal(desk: CheckDesk, arguments: JsonObject) -> str:
    """Ask for a check that can't be, and give what the model is told."""
    desk.write("Watch it.", calls(SET_UP_CHECK, arguments), DONE)
    assert desk.questions == [] and desk.checks == ()
    return desk.told[-1]


def test_the_schema_can_be_checked(desk: CheckDesk) -> None:
    for entry in desk.loop.tools.list_tools():
        assert unsupported(entry.spec.arguments_schema) == ()


def test_the_card_shows_the_check_and_start_saves_it(desk: CheckDesk) -> None:
    desk.write("Watch it.", calls(SET_UP_CHECK, LEASE))
    (asked,) = desk.questions
    assert asked["code_reason"] is None and SAID in str(asked["summary"])
    assert desk.checks == ()

    desk.write("yes", DONE)
    (check,) = desk.checks
    assert (check.id, check.name, check.from_chat) == ("the-lease", "The lease", CHAT)
    assert check.watch is not None and check.watch.account == "gmail"
    assert check.watch.looks_at[0] == Watched("Rosa", "rosa@larkspur.example")
    assert check.watch.tells == (Topic("the lease"),)
    senders = ("larkspur.example", "rosa@larkspur.example")
    assert check.starts == (OnEmail("gmail", senders),)
    assert check.connector_tools == (SEARCH,)
    assert desk.told[-1].startswith(f"Started the check the-lease. {SAID}")


def test_the_question_gives_the_app_the_check(desk: CheckDesk) -> None:
    desk.write("Watch it.", calls(SET_UP_CHECK, LEASE))
    (asked,) = desk.questions
    draft = proposed_job(asked["whole"], ("q", "h", "press"), CHAT, AT)
    assert draft is not None and draft.watch is not None
    assert (draft.job.name, draft.before) == ("The lease", None)
    pieces = draft.watch.sentence
    assert "".join(piece.text.text for piece in pieces) == SAID.split(" At night")[0]
    rosa = next(piece for piece in pieces if piece.text.text == "Rosa")
    assert (rosa.field, rosa.address) == ("looks_at", "rosa@larkspur.example")
    # The words between are code's, and what a sender is called is the model's.
    assert (pieces[0].text.source, rosa.text.source) == ("harness", "model")
    (night,) = draft.watch.rows
    assert (night.label.field, night.value.field) == (None, "at_night")
    assert draft.watch.last_month is None


def test_words_from_outside_are_marked_so_on_the_card(desk: CheckDesk) -> None:
    desk.open_mail()
    counted = {**LEASE, "last_month": 5}
    desk.write("Watch it.", calls(SEARCH, {}, "c0"), calls(SET_UP_CHECK, counted))
    (asked,) = desk.questions
    draft = proposed_job(asked["whole"], ("q", "h", "press"), CHAT, AT)
    assert draft is not None and draft.watch is not None
    assert {piece.text.source for piece in draft.watch.sentence if piece.field} == {
        "outside"
    }
    assert draft.watch.last_month == 5


def test_start_is_a_press_after_a_look_at_your_email_too(desk: CheckDesk) -> None:
    desk.open_mail()
    search = calls(SEARCH, {}, "c0")
    desk.write("Watch it.", search, calls(SET_UP_CHECK, LEASE))
    (asked,) = desk.questions
    assert asked["code_reason"] is None
    desk.write("yes", DONE)
    (check,) = desk.checks
    # What the check was made of may hold words of the email.
    assert check.outside


def test_a_check_of_pages_looks_at_its_times(desk: CheckDesk) -> None:
    end = {"date": "2027-01-31", "words": "I have a time"}
    desk.write("Watch it.", calls(SET_UP_CHECK, {**PAGE, "until": end}))
    desk.write("yes", DONE)
    (check,) = desk.checks
    assert check.starts == (AtTimes(("08:00",), ("mon", "fri")),)
    assert check.wake_on_change == ("https://passports.example/t",)
    assert check.until == Until("2027-01-31", "I have a time")
    assert check.connector_tools == ()


@pytest.mark.parametrize(
    ("changes", "told"),
    [
        ({"email": {"account": "work mail", "senders": []}}, "No email account named"),
        (
            {"email": {"account": "calendar", "senders": []}},
            "The connected ones: gmail.",
        ),
        ({"pages": PAGE["pages"]}, ONE_SOURCE),
        ({"until": {"date": "2026-11-25"}}, END_PASSED.format(day="2026-11-25")),
        (
            {"email": {"account": "gmail", "senders": [{**ROSA, "address": "Rosa"}]}},
            "s",
        ),
        ({"tells": []}, "a check of some senders must say what to tell"),
        ({"tells": [{"about": "rent", "at": "6 PM"}]}, "tell_at as 18:00"),
        ({"email": mail_from(ROSA, ROSA)}, "different email addresses"),
    ],
)
def test_a_check_that_can_not_be_is_refused_with_the_reason(
    desk: CheckDesk, changes: JsonObject, told: str
) -> None:
    assert told in refusal(desk, {**LEASE, **changes})


@pytest.mark.parametrize(
    ("pages", "told"),
    [
        ({"pages": [PASSPORTS]}, NO_TIMES),
        ({"pages": [PASSPORTS], "times": ["08:00"]}, NO_TIMES),
        ({"pages": [PASSPORTS], "every_minutes": 7}, "divide 1440"),
        (
            {
                "pages": [{"name": "it", "address": "http://a.example"}],
                "every_minutes": 60,
            },
            "https://",
        ),
    ],
)
def test_pages_need_a_time_and_a_safe_address(
    desk: CheckDesk, pages: JsonObject, told: str
) -> None:
    assert told in refusal(desk, {**PAGE, "pages": pages})


def test_it_needs_something_to_look_at_and_a_zone(desk: CheckDesk) -> None:
    bare = {key: LEASE[key] for key in ("name", "tells")}
    assert "Say what it looks at" in refusal(desk, bare)
    desk.zone = None
    assert refusal(desk, LEASE) == NO_ZONE


@pytest.mark.parametrize(
    "again",
    [
        {**LEASE, "name": "Rosa", "email": {"account": "gmail", "senders": [ROSA]}},
        {**LEASE, "name": "Rosa", "tells": [{"about": "parking"}]},
    ],
)
def test_a_second_check_of_one_source_is_named_and_refused(
    desk: CheckDesk, again: JsonObject
) -> None:
    desk.set_up()
    desk.write("And parking.", calls(SET_UP_CHECK, again), DONE)
    assert "the-lease: Reads email from Rosa" in desk.told[-1]
    assert len(desk.questions) == 1 and len(desk.checks) == 1


def test_another_source_or_an_ended_check_is_no_reason_to_refuse(
    desk: CheckDesk,
) -> None:
    desk.set_up()
    anyone: JsonObject = {"account": "gmail", "senders": []}
    desk.write("All mail.", calls(SET_UP_CHECK, {**LEASE, "email": anyone}))
    desk.write("yes", DONE)
    assert [check.id for check in desk.checks] == ["the-lease", "the-lease-2"]
    bills: JsonObject = {**LEASE, "name": "Bills", "email": anyone}
    desk.write("All of it.", calls(SET_UP_CHECK, bills), DONE)
    assert "This chat has a check on that already, the-lease-2" in desk.told[-1]
    desk.change(state="ended")
    desk.write("yes", DONE)
    desk.write("Again.", calls(SET_UP_CHECK, LEASE))
    assert len(desk.questions) == 4


def test_a_check_of_another_chat_or_account_is_no_reason_either(
    desk: CheckDesk,
) -> None:
    desk.bench.accounts = {**desk.bench.accounts, "work": ("gmail2__search",)}
    desk.set_up()
    work: JsonObject = {"account": "work", "senders": [ROSA]}
    desk.write("At work too.", calls(SET_UP_CHECK, {**LEASE, "email": work}))
    desk.write("yes", DONE)
    desk.write("Watch it.", calls(SET_UP_CHECK, LEASE), chat="another")
    desk.write("yes", DONE, chat="another")
    assert desk.told[-1].startswith("Started") and len(desk.bench.jobs()) == 2


def test_each_new_check_is_turned_back_once_to_weigh_a_question(
    desk: CheckDesk,
) -> None:
    desk.write("Watch it.", calls(SET_UP_CHECK, LEASE))
    assert desk.told == [ASK_FIRST] and len(desk.questions) == 1
    desk.write("yes", DONE)
    desk.write("And this page.", calls(SET_UP_CHECK, PAGE))
    desk.write("yes", DONE)
    assert desk.told.count(ASK_FIRST) == 2 and len(desk.checks) == 2


def test_letters_that_nobody_used_are_turned_back(desk: CheckDesk) -> None:
    slipped = {**LEASE, "tells": [{"about": "the lease,\u9493\u9c7c"}]}
    told = STRANGE_LETTERS.format(letters="\u9493\u9c7c")
    # Nor the second time, though the chat holds them in what turned them back.
    assert refusal(desk, slipped) == told and refusal(desk, slipped) == told
    desk.write("Watch for \u9493\u9c7c too.", calls(SET_UP_CHECK, slipped))
    desk.write("yes", DONE)
    assert len(desk.checks) == 1
    other: list[JsonValue] = [{"about": "\u043f\u0438\u0441\u044c\u043c\u043e"}]
    desk.change(DONE, tells=other)
    assert "nobody in this chat uses" in desk.told[-1]


LONG = (
    "the lease and every repair in the house that somebody else may have to pay for it"
)


@pytest.mark.parametrize(
    ("change", "most"),
    [
        ({"tells": [{"about": LONG}]}, 80),
        ({"until": {"words": LONG}}, 80),
        ({"email": {"account": "gmail", "senders": [{**ROSA, "name": LONG}]}}, 80),
        ({"name": LONG[:61]}, 60),
    ],
)
def test_words_that_are_too_long_are_named(
    desk: CheckDesk, change: JsonObject, most: int
) -> None:
    told = refusal(desk, {**LEASE, **change})
    assert f"{most + 1} characters long, and {most} is the most: {LONG[:60]}" in told


def test_a_model_is_not_held_to_a_length_while_it_writes(desk: CheckDesk) -> None:
    # A text held to one broke off at its last letter, often with a stray sign.
    for entry in desk.loop.deps.tools.list_tools():
        assert "maxLength" not in json.dumps(entry.spec.arguments_schema)


def test_a_sign_written_as_on_the_web_is_read_as_the_sign(desk: CheckDesk) -> None:
    desk.set_up(name="Moor &amp; Fen", tells=[{"about": "the Moor &amp; Fen parcel"}])
    (check,) = desk.checks
    assert check.name == "Moor & Fen" and check.watch is not None
    assert check.watch.tells[0].about == "the Moor & Fen parcel"


def test_it_is_not_turned_back_after_a_question(tmp_path: Path) -> None:
    desk = CheckDesk(tmp_path, asking_run_spec(SPEC))
    question: JsonObject = {
        "question": "What should reach you?",
        "answers": ["Every email", "Only what I must do"],
        "after_the_answer": "you_do_it",
    }
    desk.write("Watch the office.", calls(ASK_YOU, question))
    desk.write("Only what I must do", calls(SET_UP_CHECK, LEASE))
    assert ASK_FIRST not in desk.told and len(desk.questions) == 1


def test_last_month_is_kept_only_after_a_look_in_this_turn(desk: CheckDesk) -> None:
    desk.open_mail()
    counted = {**LEASE, "last_month": 5}
    desk.write("Watch it.", calls(SET_UP_CHECK, counted))
    desk.write("no", DONE)
    desk.write("Look first.", calls(SEARCH, {}, "c0"), calls(SET_UP_CHECK, counted))
    desk.write("no", DONE)
    # The search of the turn before says nothing of what this one counted.
    desk.write("Again.", calls(SET_UP_CHECK, counted))
    desk.write("no", DONE)
    desk.search_fails = True
    desk.write("Once more.", calls(SEARCH, {}, "c0"), calls(SET_UP_CHECK, counted))
    kept = [whole_of(asked)["last_month"] for asked in desk.questions]
    assert kept == [None, 5, None, None]
    said = ["Last month: 5." in str(asked["summary"]) for asked in desk.questions]
    assert said == [False, True, False, False]


def whole_of(asked: JsonObject) -> dict[str, JsonValue]:
    whole = asked["whole"]
    assert isinstance(whole, dict)
    return whole


def test_a_number_beside_another_tools_answer_is_not_kept(desk: CheckDesk) -> None:
    desk.set_up()
    named = calls("change_check", {"check": "the-lease", "name": "Lease"}, "c0")
    bills: JsonObject = {
        **LEASE,
        "name": "Bills",
        "email": mail_from(),
        "last_month": 5,
    }
    desk.write("Name it so, and watch.", named, calls(SET_UP_CHECK, bills))
    assert "Changed the check" in desk.told[-2]
    assert whole_of(desk.questions[-1])["last_month"] is None


def test_it_is_not_set_up_in_a_chat_of_something_else(desk: CheckDesk) -> None:
    began = {"channel": "app", "conversation": "c", "mode": None}
    copy = {"workspace": {"repo": "notes"}}
    for first, then in (
        ({**began, "job": "morning-mail"}, {}),
        ({**began, "parent": {"session": "s"}}, {}),
        (began, copy),
    ):
        events = (event(1, "session_started", first), event(2, "run_started", then))
        assert not may_live_in(events)
    assert may_live_in(
        (event(1, "session_started", began), event(2, "run_started", {}))
    )
    assert not may_live_in(())
    tool = CheckSetups(desk.parts, lambda: "UTC")
    marks: JsonObject = {"from_chat": "nowhere", "from_run": "r", "outside": False}
    refused = asyncio.run(tool.plan(SET_UP_CHECK, {**LEASE, **marks}))
    assert isinstance(refused, ToolResult) and refused.text == NOT_HERE


def test_an_id_taken_while_the_card_was_open_saves_nothing(desk: CheckDesk) -> None:
    desk.write("Watch it.", calls(SET_UP_CHECK, LEASE))
    taken = dataclasses.replace(check_job(), from_chat="another-chat")
    assert asyncio.run(desk.bench.saved.put(JobPut(taken, None, YOU), AT)) is None
    desk.write("yes", DONE)
    assert "the-lease-2" not in {check.id for check in desk.checks}


def test_the_store_has_the_last_word_on_an_id(desk: CheckDesk) -> None:
    desk.write("Watch it.", calls(SET_UP_CHECK, LEASE))
    desk.write("no", DONE)
    tool = CheckSetups(desk.parts, lambda: "UTC")
    marks: JsonObject = {"from_chat": CHAT, "from_run": "r", "outside": False}
    asked: JsonObject = {**LEASE, **marks, "kept_here": False}
    plan = asyncio.run(tool.plan(SET_UP_CHECK, asked))
    assert isinstance(plan, Plan) and plan.probe is not None
    assert asyncio.run(tool.check(plan.probe)) is False
    other = dataclasses.replace(plan, probe={**plan.probe, "id": "lease-9"})
    refused = asyncio.run(tool.apply(SET_UP_CHECK, asked, other))
    assert isinstance(refused, ToolResult)
    assert refused.text == ID_USED.format(id="lease-9") and desk.checks == ()
    asyncio.run(tool.apply(SET_UP_CHECK, asked, plan))
    assert asyncio.run(tool.check(plan.probe)) is True
    assert asyncio.run(tool.check({**plan.probe, "kind": "job_saved"})) is None


def test_an_id_taken_at_the_very_save_is_said_so(
    desk: CheckDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk.write("Watch it.", calls(SET_UP_CHECK, LEASE))
    desk.write("no", DONE)
    taken = dataclasses.replace(check_job(), id="the-lease", from_chat="another")
    assert asyncio.run(desk.bench.saved.put(JobPut(taken, None, YOU), AT)) is None

    async def none_yet() -> frozenset[str]:
        return frozenset()

    monkeypatch.setattr(desk.bench.saved, "used_ids", none_yet)
    tool = CheckSetups(desk.parts, lambda: "UTC")
    marks: JsonObject = {"from_chat": CHAT, "from_run": "r", "outside": False}
    asked: JsonObject = {**LEASE, **marks}
    plan = asyncio.run(tool.plan(SET_UP_CHECK, asked))
    assert isinstance(plan, Plan)
    refused = asyncio.run(tool.apply(SET_UP_CHECK, asked, plan))
    assert isinstance(refused, ToolResult)
    assert refused.text == ID_USED.format(id="the-lease")


@pytest.mark.parametrize(
    ("name", "used", "made"),
    [
        ("The lease", (), "the-lease"),
        ("The lease", ("the-lease", "the-lease-2"), "the-lease-3"),
        ("2 parcels!", (), "check-2-parcels"),
        ("Miete", (), "miete"),
        ("家", (), "check"),
        ("A" * 60, (), "a" * 36),
    ],
)
def test_an_id_is_made_of_the_name(name: str, used: tuple[str, ...], made: str) -> None:
    assert new_id(name, used) == made


def test_a_check_kept_on_this_mac_is_not_named_to_a_paid_run(desk: CheckDesk) -> None:
    desk.set_up()
    (check,) = desk.checks
    kept = dataclasses.replace(check, kept_here=True)
    put = JobPut(kept, job_hash(job_json(check)), YOU)
    assert asyncio.run(desk.bench.saved.put(put, AT)) is None
    desk.set_up(name="Lease mail")
    assert len(desk.checks) == 2
    assert not [text for text in desk.told if "This chat has" in text]
