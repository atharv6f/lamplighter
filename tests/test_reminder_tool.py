"""The tool that sets a reminder: what it refuses, sets, finds and takes back."""

import asyncio
from datetime import UTC, datetime

import pytest

from lamplighter.adapters import CountingIds, FakeReminders, ReminderTool
from lamplighter.adapters.reminder_tool import (
    NEEDS_A_DAY,
    NO_TITLE,
    NO_ZONE,
    NOT_A_DAY,
    NOT_A_TIME,
    SET_REMINDER,
)
from lamplighter.app.joined_compensator import JoinedCompensator
from lamplighter.app.reminder_undo import ReminderUndo
from lamplighter.ports import (
    REMINDERS_SERVER,
    Compensated,
    Failure,
    JsonObject,
    Plan,
    Reminder,
    ToolResult,
)
from tests.fake_clock import FakeClock

# Sunday 27 December 2026, 21:00 in Los Angeles: already the 28th in UTC.
NOW = datetime(2026, 12, 28, 5, 0, tzinfo=UTC)
ZONE = "America/Los_Angeles"
DENTIST: JsonObject = {
    "title": "Call the dentist",
    "day": "2026-12-28",
    "time": "12:30",
    "their_words_for_when": "tomorrow at 12:30",
}


class Bench:
    def __init__(self, zone: str | None = ZONE) -> None:
        self.lists = FakeReminders()
        self.clock = FakeClock()
        self.clock.wall = NOW
        self.tool = ReminderTool(self.lists, lambda: zone, self.clock, CountingIds())

    def plan(self, arguments: JsonObject) -> Plan | ToolResult | Failure:
        return asyncio.run(self.tool.plan(SET_REMINDER, arguments))

    def set(self, arguments: JsonObject) -> tuple[Plan, ToolResult | Failure]:
        plan = self.plan(arguments)
        assert isinstance(plan, Plan), plan
        return plan, asyncio.run(self.tool.apply(SET_REMINDER, arguments, plan))


def test_a_reminder_is_set_and_its_answer_names_the_weekday() -> None:
    bench = Bench()
    plan, result = bench.set(DENTIST)
    assert isinstance(result, ToolResult)
    assert (result.is_error, result.effect) == (False, "done")
    assert "Call the dentist, Monday 28 December 2026 at 12:30." in result.text
    (kept,) = bench.lists.held.values()
    assert (kept.day, kept.time, kept.zone) == ("2026-12-28", "12:30", ZONE)
    assert plan.probe is not None
    assert asyncio.run(bench.tool.check(plan.probe)) is True


def test_one_with_no_time_is_set_without_a_day() -> None:
    _, result = Bench().set({"title": "Buy stamps"})
    assert isinstance(result, ToolResult) and "with no time" in result.text


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"title": " "}, NO_TITLE),
        ({"title": "Call\nthe dentist"}, NO_TITLE),
        ({"title": "x" * 201}, NO_TITLE),
        ({"day": "2026-02-30"}, NOT_A_DAY),
        ({"day": "2026-12-8"}, NOT_A_DAY),
        ({"time": "24:00"}, NOT_A_TIME),
        ({"time": "9:00"}, NOT_A_TIME),
        ({"day": ""}, NEEDS_A_DAY),
        ({"day": "", "time": "", "repeats": "week"}, NEEDS_A_DAY),
        ({"day": "2026-12-27", "time": "21:00"}, "is over"),
        ({"day": "2026-12-26", "time": ""}, "is over"),
    ],
)
def test_a_reminder_that_cannot_be_is_refused_before_anything_is_saved(
    change: JsonObject, why: str
) -> None:
    got = Bench().plan({**DENTIST, **change})
    assert isinstance(got, ToolResult)
    assert (got.is_error, got.effect) == (True, "none")
    assert why in got.text


def test_the_rest_of_today_is_still_to_come() -> None:
    # The day where they are, which in UTC is over.
    bench = Bench()
    for time in ("21:01", ""):
        got = bench.plan({**DENTIST, "day": "2026-12-27", "time": time})
        assert isinstance(got, Plan)


def test_with_no_zone_nothing_is_set() -> None:
    got = Bench(zone=None).plan(DENTIST)
    assert isinstance(got, ToolResult) and got.text == NO_ZONE


def test_a_time_that_went_by_since_the_plan_is_refused() -> None:
    bench = Bench()
    arguments: JsonObject = {**DENTIST, "day": "2026-12-27", "time": "21:01"}
    plan = bench.plan(arguments)
    assert isinstance(plan, Plan)
    asyncio.run(bench.clock.sleep(120))
    got = asyncio.run(bench.tool.apply(SET_REMINDER, arguments, plan))
    assert isinstance(got, ToolResult) and got.is_error
    assert bench.lists.held == {}


def test_a_reminder_may_leave_this_mac_and_asks_for_no_yes() -> None:
    (entry,) = Bench().tool.list_tools()
    assert (entry.outward, entry.seen_by_others) == (True, False)
    assert entry.action_class == "compensable"


def test_what_the_person_must_do_first_is_told_to_the_model() -> None:
    bench = Bench()
    plan = bench.plan(DENTIST)
    assert isinstance(plan, Plan)
    bench.lists.failure = Failure("needs_user", "none", "Made up: allow it.", "test")
    got = asyncio.run(bench.tool.apply(SET_REMINDER, DENTIST, plan))
    assert got == ToolResult("Made up: allow it.", is_error=True, effect="none")


def test_one_that_may_have_been_set_is_left_to_the_check() -> None:
    bench = Bench()
    plan = bench.plan(DENTIST)
    assert isinstance(plan, Plan) and plan.probe is not None
    lost = Failure("unavailable", "unknown", "Made up: no answer.", "test")
    bench.lists.failure = lost
    assert asyncio.run(bench.tool.apply(SET_REMINDER, DENTIST, plan)) == lost
    assert asyncio.run(bench.tool.check(plan.probe)) is None
    bench.lists.failure = None
    assert asyncio.run(bench.tool.check(plan.probe)) is False
    assert asyncio.run(bench.tool.check({"kind": "job_saved", "key": "x"})) is None


def test_one_that_is_being_set_is_not_answered_for() -> None:
    class Slow(FakeReminders):
        async def add(self, reminder: Reminder) -> Failure | None:
            seen.append(await bench.tool.check(probe))
            return await super().add(reminder)

    seen: list[bool | None] = []
    bench = Bench()
    bench.tool = ReminderTool(Slow(), lambda: ZONE, bench.clock, CountingIds())
    plan = bench.plan(DENTIST)
    assert isinstance(plan, Plan) and plan.probe is not None
    probe = plan.probe
    asyncio.run(bench.tool.apply(SET_REMINDER, DENTIST, plan))
    assert seen == [None]
    assert asyncio.run(bench.tool.check(probe)) is True


def test_the_undo_takes_out_that_reminder_and_no_other() -> None:
    bench = Bench()
    plan, _ = bench.set(DENTIST)
    bench.set({"title": "Buy stamps"})
    undo = JoinedCompensator({REMINDERS_SERVER: ReminderUndo(bench.lists)}, None)
    assert plan.undo is not None
    first = asyncio.run(undo.compensate(plan.undo))
    again = asyncio.run(undo.compensate(plan.undo))
    assert first == Compensated(False, "Taken out of Reminders.")
    assert again == Compensated(False, "It was gone already.")
    assert [r.title for r in bench.lists.held.values()] == ["Buy stamps"]


def test_an_undo_goes_only_where_it_can_be_done() -> None:
    bench = Bench()
    plan, _ = bench.set(DENTIST)
    assert plan.undo is not None
    neither = JoinedCompensator({}, None)
    for recipe in (plan.undo, {**plan.undo, "server": "notes"}):
        got = asyncio.run(neither.compensate(recipe))
        assert isinstance(got, Failure)
        assert (got.kind, got.effect) == ("denied", "none")
    assert len(bench.lists.held) == 1
