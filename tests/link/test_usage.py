"""Your usage through the link: each day's cost, and the caps and limits set at once."""

import asyncio
import dataclasses
import tomllib
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from zoneinfo import ZoneInfo

from lamplighter.app.link import OwnParts
from lamplighter.app.link.usage import usage_get
from lamplighter.app.link.wire_usage import UsageParts
from lamplighter.core import DailyCaps, DayCaps
from lamplighter.core.link.confirm_level import Difference
from lamplighter.core.link.levels_usage import cap_level, limits_level
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    DayUse,
    RunLimits,
    UsageGetParams,
    UsageGetReturns,
)
from tests.link.version_kit import (
    VersionLink,
    asked,
    in_use_link,
    refused,
    rows_of,
    version_link,
)
from tests.run_history import History

TODAY = "2026-11-26"
# The limits of a run in the settings the tests start from.
LIMITS = RunLimits(steps=40, seconds=1_200, tokens=1_000_000, cost=1_000_000)


def got(link: VersionLink, days: int | None = None) -> UsageGetReturns:
    found = asyncio.run(usage_get(link.context, UsageGetParams(days=days)))
    assert isinstance(found, UsageGetReturns), found
    return found


def usage_of(link: VersionLink) -> UsageParts:
    return link.context.own.get(UsageParts)


def set_caps(link: VersionLink, **given: Any) -> object:
    return link.act("usage.set_caps", **given)


def file_table(link: VersionLink, name: str) -> dict[str, Any]:
    return tomllib.loads(link.stores.settings.read_text())[name]


def model_call(history: History, model: str, cost: int | None) -> None:
    history.add("model_request", {"deadline_ms": 600_000, "model_name": model})
    history.add("model_response", {"cost_micro_dollars": cost})


# The page.


def test_today_is_shown_against_the_caps_with_the_limits(tmp_path: Path) -> None:
    found = got(in_use_link(tmp_path))
    assert found.today == DayUse(
        day=TODAY,
        resets_at="2026-11-27T00:00:00.000Z",
        spent=0,
        cap=3_000_000,
        unpriced_calls=0,
        runs=0,
        cap_runs=100,
    )
    assert found.run_limits == LIMITS
    assert found.coding_limits is None
    assert [day.day for day in found.days] == [
        "2026-11-26",
        "2026-11-25",
        "2026-11-24",
        "2026-11-23",
        "2026-11-22",
        "2026-11-21",
        "2026-11-20",
    ]
    assert found.move_ups == {}


def test_each_day_shows_what_its_runs_spent(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    history = History().start()
    model_call(history, "frontier", 1_500)
    model_call(history, "frontier", None)
    yesterday = History("sess-yesterday").start(native_id="m2")
    model_call(yesterday, "frontier", 200)
    moved = [
        dataclasses.replace(e, at="2026-11-25T12:00:00.000Z") for e in yesterday.events
    ]
    # Older than the page's three days.
    old = History("sess-old").start(native_id="m3")
    model_call(old, "frontier", 9_000)
    older = [dataclasses.replace(e, at="2026-11-23T12:00:00.000Z") for e in old.events]
    link.saved([*history.events, *moved, *older])
    found = got(link, days=3)
    assert [(d.day, d.cost, d.unpriced_calls, d.runs) for d in found.days] == [
        (TODAY, 1_500, 1, 1),
        ("2026-11-25", 200, 0, 1),
        ("2026-11-24", 0, 0, 0),
    ]
    assert found.days[0].by_model == {"frontier": 1_500}
    assert (found.today.spent, found.today.unpriced_calls, found.today.runs) == (
        1_500,
        1,
        1,
    )


def test_runs_that_moved_up_are_counted_by_why(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    history = History()
    for number, reason in enumerate(("model_failed", "too_large", "model_failed")):
        history.start(run_id=f"run-{number}", native_id=f"m{number}")
        history.chose("local")
        model_call(history, "local", 0)
        history.chose("frontier", 1, reason)
        model_call(history, "frontier", 10)
    link.saved(history.events)
    assert got(link).move_ups == {"model_failed": 2, "too_large": 1}


def test_a_count_of_days_out_of_range_is_refused(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    for days in (0, 367):
        found = asyncio.run(usage_get(link.context, UsageGetParams(days=days)))
        assert isinstance(found, Refusal) and found.reason == "bad_request", found
    assert len(got(link, days=1).days) == 1


def test_the_coding_limits_are_shown_when_coding_is_set_up(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    limits = SimpleNamespace(
        max_steps=80, max_seconds=3_600, max_tokens=2_000_000, max_micro_dollars=5_000
    )
    coding = SimpleNamespace(limits=limits)
    parts = dataclasses.replace(usage_of(link), coding=lambda: cast(Any, coding))
    own = OwnParts([link.stores, parts])
    context = dataclasses.replace(link.context, own=own)
    found = asyncio.run(usage_get(context, UsageGetParams()))
    assert isinstance(found, UsageGetReturns), found
    assert found.coding_limits == RunLimits(
        steps=80, seconds=3_600, tokens=2_000_000, cost=5_000
    )


# The caps.


def test_a_higher_cap_needs_a_strong_yes_and_is_taken_up_at_once(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    configs = len(rows_of(link.stores))
    confirm, lines = asked(set_caps(link, day_cost=5_000_000), "strong")
    assert lines == ["The day's cap goes from $3.00 to $5.00."]
    assert set_caps(link, day_cost=5_000_000, confirm=confirm) == {"at_pos": 0}
    assert file_table(link, "service")["daily_dollars"] == 5.0
    assert usage_of(link).caps.get() == DayCaps(5_000_000, 100)
    assert got(link).today.cap == 5_000_000
    # The caps are no part of the version in use.
    assert len(rows_of(link.stores)) == configs


def test_a_lower_cap_is_a_press(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    confirm, lines = asked(set_caps(link, day_runs=20), "press")
    assert lines == ["The day's cap on runs goes from 100 to 20."]
    assert set_caps(link, day_runs=20, confirm=confirm) == {"at_pos": 0}
    assert file_table(link, "service")["daily_runs"] == 20
    assert usage_of(link).caps.get() == DayCaps(3_000_000, 20)


def test_the_caps_as_they_are_change_nothing(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    # The same cap written another way: nothing writes it again.
    text = link.stores.settings.read_text()
    link.stores.settings.write_text(
        text.replace("daily_dollars = 3.0", "daily_dollars = 3.00")
    )
    before = link.stores.settings.read_text()
    found = set_caps(link, day_cost=3_000_000, day_runs=100, run_limits=LIMITS)
    assert found == {"at_pos": 0}
    assert link.stores.settings.read_text() == before


def test_a_cap_out_of_bounds_is_refused(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    for given in ({"day_cost": 0}, {"day_cost": 100_000_001}, {"day_runs": 10_001}):
        refused(set_caps(link, **given), "bad_setting")


def test_a_hand_edit_of_another_service_key_is_kept(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    confirm, _ = asked(set_caps(link, day_runs=20), "press")
    text = link.stores.settings.read_text()
    link.stores.settings.write_text(
        text.replace("daily_runs = 100", "daily_runs = 100\nheartbeat_minutes = 7")
    )
    set_caps(link, day_runs=20, confirm=confirm)
    table = file_table(link, "service")
    assert (table["daily_runs"], table["heartbeat_minutes"]) == (20, 7)


def test_a_cap_not_set_is_not_written_back(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    # A hand edit of the dollars, which waits for a restart.
    text = link.stores.settings.read_text()
    link.stores.settings.write_text(
        text.replace("daily_dollars = 3.0", "daily_dollars = 4.0")
    )
    confirm, lines = asked(set_caps(link, day_runs=20), "press")
    assert lines == ["The day's cap on runs goes from 100 to 20."]
    set_caps(link, day_runs=20, confirm=confirm)
    table = file_table(link, "service")
    assert (table["daily_dollars"], table["daily_runs"]) == (4.0, 20)


def test_a_cap_in_millionths_comes_back_whole(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    confirm, _ = asked(set_caps(link, day_cost=2_345_678), "press")
    set_caps(link, day_cost=2_345_678, confirm=confirm)
    assert file_table(link, "service")["daily_dollars"] == 2.345678
    assert usage_of(link).caps.get().micro_dollars == 2_345_678


def test_new_caps_leave_your_other_draft_changes_out_of_use(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    configs = len(rows_of(link.stores))
    link.edit('\n[[policy.rules]]\nid = "by_hand"\ndecision = "deny"\ntool = "shell"\n')
    confirm, _ = asked(set_caps(link, day_runs=20), "press")
    set_caps(link, day_runs=20, confirm=confirm)
    assert len(rows_of(link.stores)) == configs


def test_the_day_is_counted_in_the_zone_that_turns_it(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    tokyo = ZoneInfo("Asia/Tokyo")
    usage = usage_of(link)
    parts = dataclasses.replace(
        usage,
        tally=DailyCaps(link.context.log, link.stores.clock, usage.caps, lambda: tokyo),
        day_zone=lambda: tokyo,
    )
    context = dataclasses.replace(link.context, own=OwnParts([link.stores, parts]))
    found = asyncio.run(usage_get(context, UsageGetParams(days=1)))
    assert isinstance(found, UsageGetReturns), found
    # 07:35 in UTC is 16:35 in Tokyo, whose next midnight is 15:00 UTC.
    assert (found.today.day, found.today.resets_at) == (
        TODAY,
        "2026-11-26T15:00:00.000Z",
    )


# The limits of a run.


def test_a_repeat_after_a_kill_before_the_limits_went_in_use_asks_again(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    higher = dataclasses.replace(LIMITS, steps=60)
    # The run table as the act writes it, with nothing put in use.
    text = link.stores.settings.read_text()
    link.stores.settings.write_text(text.replace("max_steps = 40", "max_steps = 60"))
    after_kill = version_link(tmp_path, "acts-after-kill.db", link.stores)
    confirm, _ = asked(set_caps(after_kill, run_limits=higher), "strong")
    assert set_caps(after_kill, run_limits=higher, confirm=confirm) == {"at_pos": 0}
    assert got(after_kill).run_limits == higher


def test_a_higher_limit_needs_a_strong_yes_and_goes_in_use(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    higher = dataclasses.replace(LIMITS, steps=60)
    confirm, lines = asked(set_caps(link, run_limits=higher), "strong")
    assert lines == [
        "A run may take 60 model calls, 1200 seconds, 1000000 tokens and $1.00."
    ]
    assert set_caps(link, run_limits=higher, confirm=confirm) == {"at_pos": 0}
    assert file_table(link, "run")["max_steps"] == 60
    assert got(link).run_limits == higher


def test_a_lower_limit_is_a_press_not_done_at_once(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    lower = dataclasses.replace(LIMITS, cost=500_000)
    confirm, _ = asked(set_caps(link, run_limits=lower), "press")
    assert set_caps(link, run_limits=lower, confirm=confirm) == {"at_pos": 0}
    assert got(link).run_limits == lower


def test_caps_and_limits_together_take_one_yes(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    lower = dataclasses.replace(LIMITS, seconds=600)
    given: dict[str, Any] = {"day_cost": 6_000_000, "run_limits": lower}
    confirm, lines = asked(set_caps(link, **given), "strong")
    assert len(lines) == 2
    assert set_caps(link, **given, confirm=confirm) == {"at_pos": 0}
    assert usage_of(link).caps.get().micro_dollars == 6_000_000
    assert got(link).run_limits == lower


def test_caps_changed_after_the_ask_make_the_yes_stale(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    higher = dataclasses.replace(LIMITS, steps=60)
    confirm, _ = asked(set_caps(link, run_limits=higher), "strong")
    usage_of(link).caps.put(DayCaps(9_000_000, 100))
    refused(set_caps(link, run_limits=higher, confirm=confirm), "challenge_gone")


def test_a_limit_the_settings_refuse_is_refused(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    found = refused(
        set_caps(link, run_limits=dataclasses.replace(LIMITS, steps=0)), "bad_setting"
    )
    assert "max_steps" in found.message.text


def test_limits_with_a_draft_that_does_not_load_are_refused(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    text = link.stores.settings.read_text()
    link.stores.settings.write_text(text.replace("max_steps = 40", "max_steps = 0"))
    higher = dataclasses.replace(LIMITS, steps=60)
    found = refused(set_caps(link, run_limits=higher), "bad_setting")
    assert "does not load" in found.message.text


# The level rules.


def test_a_cap_raised_is_strong_and_lowered_a_press() -> None:
    assert cap_level(Difference("day_cost", 3, 4), {}) == "strong"
    assert cap_level(Difference("day_cost", 4, 3), {}) == "press"


def test_a_limit_raised_is_strong_and_all_lowered_a_press() -> None:
    before = {"max_steps": 40, "max_seconds": 1_200}
    assert limits_level(Difference("run", before, {**before, "max_steps": 41}), {}) == (
        "strong"
    )
    lowered = {"max_steps": 39, "max_seconds": 600}
    assert limits_level(Difference("run", before, lowered), {}) == "press"
