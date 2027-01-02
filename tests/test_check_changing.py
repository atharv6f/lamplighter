"""The `change_check` tool: what it does at once, what it asks about, and its undo."""

import asyncio
import dataclasses
from pathlib import Path

import pytest

from lamplighter.app.check_changing import (
    CHANGE_CHECK,
    MOVED,
    NO_SUCH_CHECK,
    NOTHING_NEW,
    WHICH_ONE,
)
from lamplighter.app.check_undo import CHANGED_SINCE, PUT_BACK, CheckUndo
from lamplighter.app.folder_handles import undoer_on
from lamplighter.app.link.undo_lines import undo_line
from lamplighter.core import UndoDeps, UndoScope, undo_offered, undone_at_yes
from lamplighter.core.harness_texts import SHOWN_HAS_CHANGED
from lamplighter.core.link.proposed_job import proposed_job
from lamplighter.core.undo_plan import UndoPlan
from lamplighter.ports import (
    AtTimes,
    Compensated,
    Failure,
    JobPut,
    JsonObject,
    JsonValue,
    Plan,
    ToolResult,
    Topic,
    Undoer,
    job_hash,
    job_json,
    utc_text,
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
from tests.sqlite.helpers import AT
from tests.watch_kit import CHAT

MORE: list[JsonValue] = [{"about": "the lease"}, {"about": "parking", "at": "18:00"}]
OTHER: list[JsonValue] = [{"about": "parking"}]


@pytest.fixture
def desk(tmp_path: Path) -> CheckDesk:
    made = CheckDesk(tmp_path)
    made.set_up()
    return made


def asked_after(desk: CheckDesk) -> list[JsonObject]:
    """What you were asked since the check was set up."""
    return desk.questions[1:]


def test_one_more_topic_is_added_at_once(desk: CheckDesk) -> None:
    desk.change(DONE, tells=MORE)
    assert asked_after(desk) == []
    (check,) = desk.checks
    assert check.watch is not None
    assert check.watch.tells == (Topic("the lease"), Topic("parking", "18:00"))
    # The brief of its looks is worked out anew with it.
    assert "2. parking" in [line.text for line in check.told]
    assert desk.told[-1].startswith("Changed the check the-lease. Reads email from")


def test_so_is_one_more_after_text_from_outside(desk: CheckDesk) -> None:
    assert not desk.checks[0].outside
    desk.open_mail()
    more = calls(CHANGE_CHECK, {"check": "the-lease", "tells": MORE})
    desk.write("Look, and add it.", calls(SEARCH, {}, "c0"), more, DONE)
    assert asked_after(desk) == []
    assert desk.checks[0].outside and "Parking: at 6 PM" in desk.told[-1]


def test_a_check_with_words_from_outside_keeps_that_mark(desk: CheckDesk) -> None:
    saved_by_hand(desk, outside=True)
    desk.change(DONE, name="Lease")
    assert desk.checks[0].outside


@pytest.mark.parametrize(
    "fields",
    [
        {"tells": OTHER},
        {"at_night": "nothing"},
        {"until": {"date": "2026-12-24"}},
        {"state": "paused"},
        {"state": "ended"},
        {"email": {"senders": []}},
        {"email": {"senders": [ROSA]}},
    ],
)
def test_less_or_another_source_waits_for_a_press(
    desk: CheckDesk, fields: dict[str, JsonValue]
) -> None:
    before = desk.checks
    desk.change(**fields)
    (asked,) = asked_after(desk)
    assert asked["code_reason"] is None and desk.checks == before
    desk.write("yes", DONE)
    assert desk.checks != before


def test_the_card_of_a_change_shows_the_check_as_it_would_be(desk: CheckDesk) -> None:
    desk.change(tells=OTHER)
    desk.write("no", DONE)
    desk.change(state="paused")
    desk.write("no", DONE)
    desk.change(state="ended")
    drafts = [
        proposed_job(asked["whole"], ("q", "h", "press"), CHAT, AT)
        for asked in asked_after(desk)
    ]
    less, pause, end = (draft for draft in drafts if draft is not None)
    assert less.watch is not None and less.before is not None
    assert "parking" in [piece.text.text for piece in less.watch.sentence]
    assert (less.job.enabled, less.job.ended_at) == (True, None)
    assert (pause.job.enabled, pause.job.ended_at) == (False, None)
    assert (end.job.enabled, end.job.ended_at) == (False, AT)


def test_with_ask_before_each_change_more_asks_too(tmp_path: Path) -> None:
    desk = CheckDesk(tmp_path)
    desk.loop.default_mode = lambda: "ask"
    desk.set_up()
    desk.change(tells=MORE)
    assert len(asked_after(desk)) == 1


def test_only_what_is_given_changes(desk: CheckDesk) -> None:
    (before,) = desk.checks
    desk.change(DONE, name="Rosa and the lease")
    (after,) = desk.checks
    assert after == dataclasses.replace(before, name="Rosa and the lease")


def test_a_pause_is_turned_back_on_at_once(desk: CheckDesk) -> None:
    before = desk.checks
    desk.change(state="paused")
    desk.write("yes", DONE)
    assert desk.checks[0].paused_at is not None and "PAUSED" in desk.told[-1]
    desk.change(DONE, state="on")
    assert len(asked_after(desk)) == 1 and desk.checks == before


def test_a_change_of_an_ended_check_leaves_it_ended(desk: CheckDesk) -> None:
    desk.change(state="ended")
    desk.write("yes", DONE)
    desk.change(DONE, tells=MORE)
    assert desk.checks[0].ended_at is not None and len(asked_after(desk)) == 1


def test_the_times_of_pages_change_alone(tmp_path: Path) -> None:
    desk = CheckDesk(tmp_path)
    desk.write("Watch it.", calls("set_up_check", PAGE))
    desk.write("yes", DONE)
    call: JsonObject = {"check": "passport-times", "pages": {"times": ["07:00"]}}
    desk.write("At 7.", calls(CHANGE_CHECK, call))
    desk.write("yes", DONE)
    assert desk.checks[0].starts == (AtTimes(("07:00",), ("mon", "fri")),)
    assert desk.checks[0].wake_on_change == (PASSPORTS["address"],)
    daily: JsonObject = {"days": ["mon", "tue", "fri"]}
    more: JsonObject = {"check": "passport-times", "pages": daily}
    desk.write("Tuesdays too.", calls(CHANGE_CHECK, more), DONE)
    assert desk.checks[0].starts == (AtTimes(("07:00",), ("mon", "tue", "fri")),)
    assert len(desk.questions) == 2


def test_a_call_that_can_not_be_changes_nothing(desk: CheckDesk) -> None:
    before = desk.checks
    desk.change(DONE)
    assert desk.told[-1] == NOTHING_NEW
    desk.change(DONE, email={"account": "work"})
    assert "No email account named work" in desk.told[-1]
    desk.write("That.", calls(CHANGE_CHECK, {"check": "rent", "state": "on"}), DONE)
    assert (
        desk.told[-1] == "This chat has no check with the id rent. The ids: the-lease."
    )
    assert desk.checks == before and asked_after(desk) == []


def test_with_no_id_it_is_the_chats_only_check_that_is_on(desk: CheckDesk) -> None:
    first = desk.checks[0]
    saved_by_hand(desk, ended_at=AT)
    desk.write("Watch it.", calls("set_up_check", {**LEASE, "name": "Rent"}))
    desk.write("yes", DONE)
    desk.write("Add parking.", calls(CHANGE_CHECK, {"tells": MORE}), DONE)
    (ended, on) = desk.checks
    assert ended == dataclasses.replace(first, ended_at=AT)
    assert on.watch is not None and len(on.watch.tells) == 2
    # A change that waits for a press is made to the same one.
    desk.write("Pause it.", calls(CHANGE_CHECK, {"state": "paused"}))
    desk.write("yes", DONE)
    assert [check.paused_at is None for check in desk.checks] == [True, False]


def test_with_no_id_and_two_checks_it_asks_which_one(desk: CheckDesk) -> None:
    anyone: JsonObject = {"account": "gmail", "senders": []}
    second = {**LEASE, "name": "Bills", "email": anyone}
    desk.write("All mail.", calls("set_up_check", second))
    desk.write("yes", DONE)
    before = desk.checks
    desk.write("Pause it.", calls(CHANGE_CHECK, {"state": "paused"}), DONE)
    assert desk.told[-1] in {
        WHICH_ONE.format(ids=ids) for ids in ("the-lease, bills", "bills, the-lease")
    }
    assert desk.checks == before


def test_a_check_is_changed_only_from_its_own_chat(desk: CheckDesk) -> None:
    before = desk.checks
    call = calls(CHANGE_CHECK, {"check": "the-lease", "tells": MORE})
    desk.write("Add it.", call, DONE, chat="another")
    events = asyncio.run(desk.loop.events("another"))
    (told,) = [e.payload["text"] for e in events if e.type == "tool_result"]
    assert told == NO_SUCH_CHECK.format(id="the-lease", ids="none")
    assert desk.checks == before


def test_a_change_to_the_source_of_another_check_is_refused(desk: CheckDesk) -> None:
    anyone: JsonObject = {"account": "gmail", "senders": []}
    second = {**LEASE, "name": "Bills", "email": anyone}
    desk.write("All mail.", calls("set_up_check", second))
    desk.write("yes", DONE)
    before = desk.checks
    call: JsonObject = {"check": "bills", "email": {"senders": [ROSA]}}
    desk.write("Only Rosa.", calls(CHANGE_CHECK, call), DONE)
    assert "This chat has a check on that already, the-lease" in desk.told[-1]
    assert desk.checks == before


def test_two_checks_of_one_source_can_each_still_be_paused(desk: CheckDesk) -> None:
    (first,) = desk.checks
    desk.change(state="ended")
    desk.write("yes", DONE)
    desk.write("Again.", calls("set_up_check", {**LEASE, "name": "Rent"}))
    desk.write("yes", DONE)
    before = desk.checks
    desk.change(DONE, state="on")
    assert "already, rent" in desk.told[-1] and desk.checks == before

    saved_by_hand(desk, ended_at=first.ended_at)
    desk.change(state="paused")
    assert len(desk.questions) == 4


def test_a_job_that_is_no_check_is_not_changed_here(desk: CheckDesk) -> None:
    job = dataclasses.replace(desk.checks[0], id="news", watch=None)
    at = utc_text(desk.clock.now())
    assert asyncio.run(desk.bench.saved.put(JobPut(job, None, YOU), at)) is None
    desk.write("Stop.", calls(CHANGE_CHECK, {"check": "news", "state": "ended"}), DONE)
    assert desk.told[-1] == NO_SUCH_CHECK.format(id="news", ids="the-lease")


def saved_by_hand(desk: CheckDesk, **fields: object) -> None:
    """Change the check as another place of the app would."""
    before = desk.checks[0]
    after = dataclasses.replace(before, **fields)  # pyright: ignore[reportArgumentType]
    put = JobPut(after, job_hash(job_json(before)), YOU)
    at = utc_text(desk.clock.now())
    assert asyncio.run(desk.bench.saved.put(put, at)) is None


def test_a_press_saves_nothing_once_the_check_is_another(desk: CheckDesk) -> None:
    desk.change(tells=OTHER)
    saved_by_hand(desk, name="Mine")
    desk.write("yes", DONE)
    assert desk.told[-1] == SHOWN_HAS_CHANGED and desk.checks[0].name == "Mine"


def test_a_change_made_at_once_saves_nothing_if_it_would_tell_less_by_then(
    desk: CheckDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The check gets a topic of its own between the decision and the change.
    tools = desk.loop.tools
    plan = tools.plan
    planned: list[str] = []

    async def plans(name: str, arguments: JsonObject) -> Plan | ToolResult | Failure:
        if planned:
            saved = await desk.bench.saved.all()
            assert not isinstance(saved, Failure)
            before = saved[0].job
            assert before.watch is not None
            tells = (*before.watch.tells, Topic("the garage"))
            watch = dataclasses.replace(before.watch, tells=tells)
            after = dataclasses.replace(before, watch=watch)
            put = JobPut(after, job_hash(job_json(before)), YOU)
            assert await desk.bench.saved.put(put, utc_text(desk.clock.now())) is None
        planned.append(name)
        return await plan(name, arguments)

    monkeypatch.setattr(tools, "plan", plans)
    desk.change(DONE, tells=MORE)
    assert len(planned) == 2 and desk.told[-1] == SHOWN_HAS_CHANGED
    watch = desk.checks[0].watch
    assert watch is not None and Topic("the garage") in watch.tells


def test_a_change_between_the_plan_and_the_save_is_refused(desk: CheckDesk) -> None:
    tool = desk.loop.tools
    marks: JsonObject = {"from_chat": CHAT, "from_run": "r", "outside": False}
    asked: JsonObject = {"check": "the-lease", "tells": MORE, **marks}
    plan = asyncio.run(tool.plan(CHANGE_CHECK, asked))
    assert isinstance(plan, Plan) and plan.probe is not None
    assert asyncio.run(tool.check(plan.probe)) is False
    saved_by_hand(desk, name="Mine")
    refused = asyncio.run(tool.apply(CHANGE_CHECK, asked, plan))
    assert isinstance(refused, ToolResult) and refused.text == MOVED
    assert asyncio.run(tool.check(plan.probe)) is None


# Its undo.


def undo_deps(desk: CheckDesk, files: Undoer) -> UndoDeps:
    loop = desk.loop
    undo = CheckUndo(desk.bench.saved, desk.clock)
    return UndoDeps(loop.log, loop.ledger, loop.blobs, loop.clock, files, undo)


def test_an_undo_of_the_run_puts_the_check_back(
    desk: CheckDesk, tmp_path: Path
) -> None:
    before = desk.checks
    desk.change(DONE, tells=MORE)
    scope = UndoScope(run=2, and_later=False, effect_id=None)
    with undoer_on(desk.loop.blobs)(str(tmp_path)) as files:
        deps = undo_deps(desk, files)
        plan = asyncio.run(undo_offered(CHAT, scope, deps))
        assert isinstance(plan, UndoPlan), plan
        ended = asyncio.run(undone_at_yes(CHAT, plan, deps))
    line = undo_line(plan.items[0])
    assert (line.heading, line.makes_up, line.makes_up_by) == ("will_undo", False, None)
    assert line.check is not None and line.check.text == "The lease"
    assert isinstance(ended, str), ended
    assert desk.checks == before
    # It put back a thing of Lamplighter's, so nothing left this Mac.
    rows = asyncio.run(desk.loop.ledger.effects_of(CHAT))
    assert not isinstance(rows, Failure)
    last = rows[-1].action
    assert last.tool != CHANGE_CHECK
    assert (last.outward, last.seen_by_others) == (False, False)


def test_an_undo_leaves_a_later_change_alone(desk: CheckDesk) -> None:
    desk.change(DONE, tells=MORE)
    effects = asyncio.run(desk.loop.ledger.effects_of(CHAT))
    assert not isinstance(effects, Failure)
    (row,) = [each for each in effects if each.action.tool == CHANGE_CHECK]
    assert row.undo is not None
    undo = CheckUndo(desk.bench.saved, desk.clock)
    put_back = asyncio.run(undo.compensate(row.undo))
    assert put_back == Compensated(False, PUT_BACK)
    again = asyncio.run(undo.compensate(row.undo))
    assert isinstance(again, Failure) and again.message == CHANGED_SINCE


def kept_here(desk: CheckDesk) -> None:
    (check,) = desk.checks
    put = JobPut(
        dataclasses.replace(check, kept_here=True), job_hash(job_json(check)), YOU
    )
    assert asyncio.run(desk.bench.saved.put(put, AT)) is None


def test_a_check_kept_on_this_mac_is_as_none_to_a_paid_run(desk: CheckDesk) -> None:
    kept_here(desk)
    before = desk.checks
    desk.change(DONE, state="paused")
    assert desk.told[-1] == NO_SUCH_CHECK.format(id="the-lease", ids="none")
    (result,) = [
        event for event in desk.events if event.payload.get("left_out") is not None
    ]
    assert "the-lease" in str(result.payload["left_out"])
    assert desk.checks == before


def test_nor_is_it_the_only_check_when_no_id_is_given(desk: CheckDesk) -> None:
    kept_here(desk)
    before = desk.checks
    desk.write("Pause it.", calls(CHANGE_CHECK, {"state": "paused"}), DONE)
    assert desk.told[-1] == WHICH_ONE.format(ids="none")
    (result,) = [
        event for event in desk.events if event.payload.get("left_out") is not None
    ]
    assert "the-lease" in str(result.payload["left_out"])
    assert desk.checks == before
