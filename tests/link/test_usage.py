"""Your usage through the link: each day's cost, and your limits, set and taken away."""

import asyncio
import dataclasses
import tomllib
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from lamplighter.app.link import OwnParts
from lamplighter.app.link.usage import usage_get
from lamplighter.app.link.wire_usage import UsageParts
from lamplighter.core import NO_LIMITS, DailyCaps, DayCaps, RunLimits
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    DayUse,
    UsageGetParams,
    UsageGetReturns,
    UsageLimits,
)
from tests.link.version_kit import (
    VersionLink,
    in_use_link,
    refused,
    rows_of,
)
from tests.run_history import History

TODAY = "2026-11-26"
# One of each limit.
EACH = {
    "day_cost": 3_000_000,
    "day_runs": 100,
    "run_cost": 2_345_678,
    "run_seconds": 1_200,
    "run_steps": 40,
}
# The keys of the settings file that hold them.
KEYS = {
    "daily_dollars": 3.0,
    "daily_runs": 100,
    "run_dollars": 2.345678,
    "run_seconds": 1_200,
    "run_steps": 40,
}


def got(link: VersionLink, days: int | None = None) -> UsageGetReturns:
    found = asyncio.run(usage_get(link.context, UsageGetParams(days=days)))
    assert isinstance(found, UsageGetReturns), found
    return found


def usage_of(link: VersionLink) -> UsageParts:
    return link.context.own.get(UsageParts)


def set_limits(link: VersionLink, **limits: int) -> object:
    return link.act("usage.set_limits", limits=UsageLimits(**limits))


def in_file(link: VersionLink) -> dict[str, Any]:
    return tomllib.loads(link.stores.settings.read_text())["service"]


def model_call(history: History, model: str, cost: int | None) -> None:
    history.add("model_request", {"deadline_ms": 600_000, "model_name": model})
    history.add("model_response", {"cost_micro_dollars": cost})


# The page.


def test_today_is_shown_with_no_limits_when_none_is_set(tmp_path: Path) -> None:
    found = got(in_use_link(tmp_path))
    assert found.today == DayUse(
        day=TODAY,
        resets_at="2026-11-27T00:00:00.000Z",
        spent=0,
        unpriced_calls=0,
        runs=0,
    )
    assert found.limits == UsageLimits()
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


# The limits.


def test_each_limit_is_written_and_holds_at_once_with_no_yes(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    configs = len(rows_of(link.stores))
    assert set_limits(link, **EACH) == {"at_pos": 0}
    assert {key: in_file(link)[key] for key in KEYS} == KEYS
    assert usage_of(link).caps.get() == DayCaps(3_000_000, 100)
    assert usage_of(link).run_limits.get() == RunLimits(
        steps=40, seconds=1_200, micro_dollars=2_345_678
    )
    found = got(link)
    assert found.limits == UsageLimits(**EACH)
    assert (found.today.cap, found.today.cap_runs) == (3_000_000, 100)
    # They are no part of the version in use, so none is made.
    assert len(rows_of(link.stores)) == configs


def test_the_open_pages_are_told_that_a_limit_changed(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    told: list[None] = []
    link.context.signals.status_changed = lambda: told.append(None)
    set_limits(link, run_steps=80)
    assert told == [None]


def test_a_limit_left_out_is_taken_away(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    set_limits(link, **EACH)
    assert set_limits(link, run_steps=80) == {"at_pos": 0}
    table = in_file(link)
    assert table["run_steps"] == 80
    assert not (KEYS.keys() - {"run_steps"}) & table.keys()
    assert usage_of(link).caps.get() == DayCaps()
    assert usage_of(link).run_limits.get() == RunLimits(steps=80)
    set_limits(link)
    assert usage_of(link).run_limits.get() == NO_LIMITS
    assert not KEYS.keys() & in_file(link).keys()


def test_the_limits_as_they_are_write_nothing(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    set_limits(link, **EACH)
    # The same limit written another way: nothing writes it again.
    settings = link.stores.settings
    text = settings.read_text().replace("daily_dollars = 3.0", "daily_dollars = 3.00")
    settings.write_text(text)
    assert set_limits(link, **EACH) == {"at_pos": 0}
    assert settings.read_text() == text


def test_a_limit_out_of_bounds_is_refused_and_changes_nothing(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    before = link.stores.settings.read_text()
    refusals = [
        ({"day_cost": 0}, "A limit on spend must be above $0 and at most $10,000."),
        ({"run_cost": 10_000_000_001}, "A limit on spend must be above $0"),
        ({"day_runs": 10_001}, "A limit on daily runs must be from 1 to 10,000."),
        ({"run_seconds": 604_801}, "A limit on run seconds must be from 1 to 604,800."),
        ({"run_steps": 0}, "A limit on run steps must be from 1 to 10,000."),
    ]
    for given, says in refusals:
        assert says in refused(set_limits(link, **given), "bad_setting").message.text
    assert link.stores.settings.read_text() == before
    assert usage_of(link).run_limits.get() == NO_LIMITS


def test_a_hand_edit_of_a_key_not_changed_is_kept(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    set_limits(link, day_cost=3_000_000, day_runs=100)
    # The dollars edited by hand, which waits for a restart, and another key.
    text = link.stores.settings.read_text()
    link.stores.settings.write_text(
        text.replace(
            "daily_dollars = 3.0", "daily_dollars = 4.0\nheartbeat_minutes = 7"
        )
    )
    set_limits(link, day_cost=3_000_000, day_runs=20)
    table = in_file(link)
    assert table["heartbeat_minutes"] == 7
    assert (table["daily_dollars"], table["daily_runs"]) == (4.0, 20)


def test_limits_can_be_set_while_a_draft_of_yours_does_not_load(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    link.edit('\n[[policy.rules]]\nid = "by_hand"\ndecision = "no such"\n')
    assert set_limits(link, run_steps=80) == {"at_pos": 0}
    assert in_file(link)["run_steps"] == 80


def test_a_settings_file_that_does_not_read_is_refused(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    link.stores.settings.write_text("[service\n")
    refused(set_limits(link, run_steps=80), "bad_setting")
    assert usage_of(link).run_limits.get() == NO_LIMITS
