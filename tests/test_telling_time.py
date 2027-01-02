"""Tests of when a thing that a check found is told."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from lamplighter.core.telling_time import TellPlan, soonest_first, tell_plan
from lamplighter.ports import (
    SavedFinding,
    ScheduledJob,
    Topic,
    Until,
    Watch,
    utc_text,
)
from tests.watch_kit import ANYONE, EMAIL, LEASE, PARKING, check_job, finding

LA = ZoneInfo("America/Los_Angeles")


def at(text: str, zone: ZoneInfo = LA) -> datetime:
    return datetime.fromisoformat(f"2026-12-{text}").replace(tzinfo=zone)


def found(when: str, name: str = "one", **changes: object) -> SavedFinding:
    by = changes.get("by")
    if isinstance(by, str):
        changes["by"] = utc_text(at(by))
    return SavedFinding(finding(name, **{"found_at": utc_text(at(when)), **changes}))


def plan(
    now: str,
    *waiting: SavedFinding,
    job: ScheduledJob | None = None,
    told: Sequence[SavedFinding] = (),
    zone: ZoneInfo = LA,
) -> TellPlan:
    job = job or check_job()
    return tell_plan(waiting, {job.id: job}, {job.id: told}, at(now), zone)


def told_at(now: str, saved: SavedFinding, watch: Watch) -> bool:
    given = plan(now, saved, job=check_job(watch))
    return bool(given.uncounted or given.counted)


def test_what_is_told_right_away_is_told_at_the_next_tick() -> None:
    assert plan("26T15:05", found("26T15:04")) == TellPlan(uncounted=["one"])


@pytest.mark.parametrize(
    ("now", "by", "told"),
    [
        ("26T17:59", None, False),
        ("26T18:00", None, True),
        # What must be done before six can't wait for it.
        ("26T15:05", "26T17:00", True),
        ("26T15:05", "26T19:00", False),
        # A moment that has passed hurries nothing.
        ("26T15:05", "26T14:00", False),
    ],
)
def test_a_topic_with_a_time_waits_for_it(now: str, by: str | None, told: bool) -> None:
    watch = replace(EMAIL, tells=(LEASE, PARKING))
    saved = found("26T15:04", topic=PARKING.about, by=by)
    assert told_at(now, saved, watch) is told


def test_what_was_found_after_the_time_waits_for_the_next_day() -> None:
    watch = replace(EMAIL, tells=(PARKING,))
    saved = found("26T18:01", topic=PARKING.about)
    assert not told_at("27T17:00", saved, watch)
    assert told_at("27T18:00", saved, watch)


@pytest.mark.parametrize(
    ("now", "by", "told"),
    [
        ("26T21:59", None, True),
        ("26T22:00", None, False),
        ("27T06:59", None, False),
        ("27T07:00", None, True),
        ("26T23:00", "27T09:00", True),
        ("26T23:00", "27T23:59", True),
        ("26T23:00", "28T09:00", False),
        ("27T02:00", "27T23:00", True),
        ("27T02:00", "28T09:00", False),
        ("26T23:00", "26T22:30", False),
    ],
)
def test_at_night_only_what_is_due_the_next_day_is_told(
    now: str, by: str | None, told: bool
) -> None:
    assert told_at(now, found("26T15:00", by=by), EMAIL) is told


def test_the_night_rule_you_chose_holds() -> None:
    due, news = found("26T22:30", by="27T09:00"), found("26T22:30")
    assert told_at("26T23:00", news, replace(EMAIL, at_night="anything"))
    assert not told_at("26T23:00", due, replace(EMAIL, at_night="nothing"))


def test_a_time_you_chose_in_the_night_holds() -> None:
    late = Topic("the night bus", "23:00")
    saved = found("26T15:00", topic=late.about)
    watch = replace(EMAIL, tells=(late,), at_night="nothing")
    assert told_at("26T23:00", saved, watch)


def test_the_night_is_the_one_where_you_are_now() -> None:
    saved = found("26T15:04")
    assert plan("26T15:05", saved, zone=ZoneInfo("Europe/Paris")) == TellPlan()


def test_a_check_you_changed_tells_by_its_new_times() -> None:
    later = replace(EMAIL, tells=(replace(LEASE, tell_at="18:00"),))
    assert not told_at("26T15:05", found("26T15:04"), later)


def test_a_topic_you_took_out_is_never_told() -> None:
    watch = replace(EMAIL, tells=(PARKING,))
    assert plan("26T15:05", found("26T15:04"), job=check_job(watch)) == TellPlan(
        dropped=["one"]
    )


def test_a_paused_check_waits_and_an_ended_one_still_tells() -> None:
    saved, job = found("26T15:04"), check_job()
    paused = replace(job, paused_at="2026-12-26T10:00:00.000Z")
    ended = replace(job, ended_at="2026-12-26T10:00:00.000Z")
    over = replace(job, until=Until("2026-12-25"))
    assert plan("26T15:05", saved, job=paused) == TellPlan()
    assert plan("26T15:05", saved, job=ended).uncounted == ["one"]
    assert plan("26T15:05", saved, job=over).uncounted == ["one"]


def test_what_is_due_already_is_not_settled_again() -> None:
    saved = replace(found("26T15:04"), due_at=utc_text(at("26T15:04")))
    assert plan("26T15:05", saved) == TellPlan()


def wide(when: str, name: str, **changes: object) -> SavedFinding:
    return found(when, name, topic=None, **changes)


def counted(when: str, name: str) -> SavedFinding:
    return replace(wide(when, name), due_at=utc_text(at(when)), counted=True)


WIDE = check_job(ANYONE)


def test_a_wide_check_tells_two_a_day_as_they_come() -> None:
    three = [wide("26T15:00", name) for name in ("a", "b", "c")]
    assert plan("26T15:05", *three, job=WIDE) == TellPlan(counted=["a", "b"])
    told = [counted("26T09:00", "x"), counted("25T23:00", "old")]
    assert plan("26T15:05", *three, job=WIDE, told=told).counted == ["a"]


def test_the_rest_comes_in_the_morning_and_takes_no_place() -> None:
    told = [counted("26T09:00", "x"), counted("26T10:00", "y")]
    rest = [wide("26T15:00", "a"), wide("26T16:00", "b", by="27T12:00")]
    for now in ("26T21:00", "27T06:59"):
        assert plan(now, rest[0], job=WIDE, told=told).uncounted == []
    morning = plan("27T07:00", *rest, job=WIDE, told=told)
    assert morning == TellPlan(uncounted=["b", "a"])


def test_what_is_too_late_by_morning_is_told_over_the_two() -> None:
    told = [counted("26T09:00", "x"), counted("26T10:00", "y")]
    urgent = wide("26T15:00", "a", by="26T20:00")
    news = wide("26T15:00", "b", by="28T20:00")
    given = plan("26T15:05", urgent, news, job=WIDE, told=told)
    assert given == TellPlan(uncounted=["a"])


def test_trouble_takes_no_place() -> None:
    saved = wide("26T15:00", "t", kind="trouble")
    assert plan("26T15:05", saved, job=WIDE).uncounted == ["t"]


def test_what_is_due_soonest_is_read_first() -> None:
    given = [
        found("26T15:00", "news"),
        found("26T15:02", "late", by="28T10:00"),
        found("26T15:03", "soon", by="27T10:00"),
    ]
    names = [saved.finding.id for saved in soonest_first(given)]
    assert names == ["soon", "late", "news"]
