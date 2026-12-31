"""Your limits through the link: shown, set and taken away."""

import asyncio
import tomllib
from pathlib import Path
from typing import Any

from lamplighter.app.link.usage import usage_limits
from lamplighter.app.link.wire_usage import UsageParts
from lamplighter.core import NO_LIMITS, DayCaps, RunLimits
from lamplighter.ports.owner_records import (
    UsageLimits,
    UsageLimitsParams,
    UsageLimitsReturns,
)
from tests.link.version_kit import (
    VersionLink,
    in_use_link,
    refused,
    rows_of,
)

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


def limits_shown(link: VersionLink) -> UsageLimits:
    found = asyncio.run(usage_limits(link.context, UsageLimitsParams()))
    assert isinstance(found, UsageLimitsReturns), found
    return found.limits


def usage_of(link: VersionLink) -> UsageParts:
    return link.context.own.get(UsageParts)


def set_limits(link: VersionLink, **limits: int) -> object:
    return link.act("usage.set_limits", limits=UsageLimits(**limits))


def in_file(link: VersionLink) -> dict[str, Any]:
    return tomllib.loads(link.stores.settings.read_text())["service"]


# The limits.


def test_each_limit_is_written_and_holds_at_once_with_no_yes(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    configs = len(rows_of(link.stores))
    # By default there are none.
    assert limits_shown(link) == UsageLimits()
    assert set_limits(link, **EACH) == {"at_pos": 0}
    assert {key: in_file(link)[key] for key in KEYS} == KEYS
    assert usage_of(link).caps.get() == DayCaps(3_000_000, 100)
    assert usage_of(link).run_limits.get() == RunLimits(
        steps=40, seconds=1_200, micro_dollars=2_345_678
    )
    assert limits_shown(link) == UsageLimits(**EACH)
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
