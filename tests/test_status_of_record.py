"""The status's lines, drawn from the link's record, are the service's own."""

import dataclasses
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from lamplighter.core import status_facts_of, status_text
from lamplighter.core.link import status_record
from lamplighter.core.status_text import (
    Asking,
    Health,
    JobName,
    NextJob,
    StatusFacts,
    Working,
)
from lamplighter.ports import owner_records as records
from tests.fake_clock import START
from tests.test_status_text import FACTS, ZONE

SETTINGS = records.OwnerSettings(
    zone=ZONE.key,
    default_mode="auto",
    default_thinking="normal",
    default_answers="normal",
    notices_to_phone=False,
    trace_viewer_up=False,
    day_follows_zone=False,
)
BUSY = dataclasses.replace(
    FACTS,
    working=(
        Working("s" * 64, 3, "2026-11-26T07:00:00.000Z"),
        Working("t" * 64, 1, "2026-11-26T07:30:00.000Z", JobName("tidy", True)),
    ),
    asking=(
        Asking(
            "write_file",
            "s" * 64,
            "2026-11-26T09:00:00.000Z",
            "q1",
            JobName("tidy", False, rehearsal=True),
        ),
    ),
    next_jobs=(NextJob(JobName("tidy", False), START + timedelta(hours=3)),),
    unused_copies=None,
    last_ping=START - timedelta(minutes=4),
    health=(
        Health("Phoenix", None),
        Health("local model", START - timedelta(minutes=9)),
    ),
    telegram_stopped="its token was refused.",
    telegram_taken_since="2026-11-26T06:00:00.000Z",
    from_others=2,
)


def _again(facts: StatusFacts, settings: records.OwnerSettings) -> str:
    record = status_record(facts, reading=False, results_waiting=0, keep_here=False)
    return status_text(status_facts_of(record, settings))


@pytest.mark.parametrize(
    "facts",
    [
        FACTS,
        BUSY,
        dataclasses.replace(FACTS, safe_mode=True, kept_messages=3),
        dataclasses.replace(FACTS, telegram_set_up=False, heartbeat_set_up=False),
    ],
)
def test_the_record_gives_back_the_service_s_own_lines(facts: StatusFacts) -> None:
    assert _again(facts, SETTINGS) == status_text(facts)
    # The facts too, so a line the text gains later reads the same.
    record = status_record(facts, reading=False, results_waiting=0, keep_here=False)
    assert status_facts_of(record, SETTINGS) == _to_the_millisecond(facts)


def test_the_day_is_named_by_your_zone_when_it_turns_at_your_midnight() -> None:
    yours = dataclasses.replace(FACTS, counted_zone=ZONE.key)
    follows = dataclasses.replace(SETTINGS, day_follows_zone=True)
    assert _again(yours, follows) == status_text(yours)
    assert f"Today ({ZONE.key})" in _again(yours, follows)


def test_with_no_zone_set_times_are_shown_in_utc() -> None:
    in_utc = dataclasses.replace(FACTS, zone=ZoneInfo("UTC"))
    assert _again(in_utc, dataclasses.replace(SETTINGS, zone=None)) == status_text(
        in_utc
    )


def _to_the_millisecond(facts: StatusFacts) -> StatusFacts:
    # A saved time keeps milliseconds, cut, never rounded.
    def cut(moment: datetime) -> datetime:
        return moment.replace(microsecond=moment.microsecond // 1000 * 1000)

    return dataclasses.replace(
        facts,
        now=cut(facts.now),
        up_since=cut(facts.up_since),
        last_ping=None if facts.last_ping is None else cut(facts.last_ping),
        health=tuple(
            Health(one.name, None if one.down_since is None else cut(one.down_since))
            for one in facts.health
        ),
        next_jobs=tuple(NextJob(one.job, cut(one.at)) for one in facts.next_jobs),
    )
