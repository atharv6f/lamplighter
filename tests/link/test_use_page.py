"""What the Usage page shows of some days, and what its filter keeps of them."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from lamplighter.core.link import use_page
from lamplighter.core.link.use_names import JobFacts, UseNames
from lamplighter.core.link.use_page import UsePick, UseShown, use_shown
from lamplighter.ports import COMMENT_CHANNEL, side_log_id
from lamplighter.ports import owner_records as records
from tests.link.test_use_answer import tallied
from tests.span_kit import START_MS, MadeUpLog

UTC = ZoneInfo("UTC")
HOUR = 3_600_000
# The log's times are counted from its start.
MORNING = 0
MONDAY, TUESDAY = date(2026, 11, 26), date(2026, 11, 27)
NAMES = UseNames(
    jobs={"brief": JobFacts("Morning brief", kept_here=False, outside=True)},
    folders={"f1": "House"},
    asker="you",
)


def works(
    log: MadeUpLog,
    session: str,
    at_ms: int,
    cost: int | None,
    seconds: int = 60,
    model: str = "opus",
    label: str | None = None,
) -> None:
    """Add a run of one model call, which ends at `at_ms`."""
    run = log.run(session, f"run-{session}-{at_ms}")
    run.start(at_ms=at_ms)
    run.request(model=model, label=label or model.title(), at_ms=at_ms)
    run.reply(cost=cost, duration_ms=seconds * 1_000, at_ms=at_ms)
    run.end(at_ms=at_ms)


def named(log: MadeUpLog, session: str, name: str, folder: str | None = None) -> None:
    payload = {"session": session, "name": name, "folder": folder}
    log.add(side_log_id(session), None, "session_named", payload)


def job_works(log: MadeUpLog, session: str, job: str, at_ms: int, cost: int) -> None:
    started = {"channel": "jobs", "mode": None}
    log.add(session, None, "session_started", started, at_ms=at_ms)
    first = {"text": "Go.", "outside": False, "job_id": job}
    log.add(session, "run-1", "user_message", first, at_ms=at_ms)
    works(log, session, at_ms, cost)


def two_days() -> MadeUpLog:
    """Give chats in and out of a folder, two jobs and a deleted chat's money."""
    log = MadeUpLog()
    named(log, "lease", "The lease", "f1")
    named(log, "tea", "Tea")
    works(log, "lease", MORNING, 300)
    works(log, "lease", MORNING + 24 * HOUR, 200, model="haiku")
    works(log, "tea", MORNING, None, seconds=30, model="local")
    job_works(log, "s-brief", "brief", MORNING, 50)
    job_works(log, "s-gone", "gone", MORNING, 7)
    spent = {
        "at": START_MS,
        "model": "opus",
        "label": "Opus",
        "micro_dollars": 1_000,
        "unpriced": 0,
        "runs": 1,
        "ms": 9_000,
    }
    gone = {"session": "old", "events": 6, "spent": [spent]}
    log.add("service", None, "session_deleted", gone, at_ms=MORNING + 24 * HOUR)
    noted = {"micro_dollars": 5, "runs": 0}
    log.add("service", None, "spend_noted", noted, at_ms=MORNING)
    return log


def shown(
    log: MadeUpLog,
    *keep: records.UseKey,
    first: date = MONDAY,
    last: date = TUESDAY,
    zone: ZoneInfo = UTC,
) -> UseShown:
    return use_shown(tallied(log), NAMES, UsePick(first, last, keep), zone, ["local"])


def rows(found: tuple[records.UseRow, ...]) -> list[tuple[str, str | None, int]]:
    return [
        (row.key.kind, None if row.name is None else row.name.text, row.took.cost)
        for row in found
    ]


def test_each_list_adds_up_to_the_same_sum() -> None:
    found = shown(two_days())
    assert (found.total.cost, found.total.work_ms) == (1_562, 279_000)
    assert [(day.day, day.took.cost) for day in found.days] == [
        ("2026-11-26", 1_362),
        ("2026-11-27", 200),
    ]
    assert rows(found.things) == [
        ("deleted_chats", None, 1_000),
        ("chat", "The lease", 500),
        ("job", "Morning brief", 50),
        ("deleted_jobs", None, 7),
        ("other", None, 5),
        ("chat", "Tea", 0),
    ]
    assert rows(found.folders) == [
        ("deleted_chats", None, 1_000),
        ("folder", "House", 500),
        ("jobs", None, 57),
        ("other", None, 5),
        ("no_folder", None, 0),
    ]
    assert rows(found.models) == [
        ("model", "Opus", 1_357),
        ("model", "Haiku", 200),
        ("other", None, 5),
        ("model", "Local", 0),
    ]
    job = found.things[2]
    assert job.name is not None and job.name.source == "outside"


def test_a_call_on_this_mac_is_free_and_not_without_a_price() -> None:
    log = two_days()
    works(log, "tea", MORNING, None, model="unpriced")
    tea = next(row for row in shown(log).things if row.key.id == "tea")
    assert (tea.took.cost, tea.took.unpriced_calls) == (0, 1)


def test_a_model_that_got_another_label_is_one_row_under_its_newest() -> None:
    log = MadeUpLog()
    # The chat with the older call is the later one in the log.
    works(log, "tea", MORNING + HOUR, 20, model="home", label="Garden 35B")
    works(log, "lease", MORNING, 10, model="home", label="home")
    assert rows(shown(log).models) == [("model", "Garden 35B", 30)]


def test_the_filter_keeps_any_of_its_places_and_any_of_its_models() -> None:
    log = two_days()
    house = records.UseKey(kind="folder", id="f1")
    tea = records.UseKey(kind="chat", id="tea")
    opus = records.UseKey(kind="model", id="opus")
    haiku = records.UseKey(kind="model", id="haiku")
    assert shown(log, house).total.cost == 500
    assert rows(shown(log, house, tea).things) == [
        ("chat", "The lease", 500),
        ("chat", "Tea", 0),
    ]
    assert shown(log, opus, haiku).total.cost == 1_557
    assert shown(log, house, haiku).total.cost == 200
    assert shown(log, tea, haiku) == UseShown(
        records.UseAmount(cost=0, unpriced_calls=0, work_ms=0), (), (), (), ()
    )


def test_only_the_days_asked_for_count_in_the_zone_you_are_in() -> None:
    log = two_days()
    assert shown(log, last=MONDAY).total.cost == 1_362
    # Each morning in UTC is still the evening before on Hawaii's clocks.
    west = shown(log, last=MONDAY, zone=ZoneInfo("Pacific/Honolulu"))
    assert west.total.cost == 200


def test_a_day_starts_with_its_first_moment() -> None:
    log = MadeUpLog()
    midnight = datetime(2026, 11, 27, tzinfo=UTC).timestamp() * 1_000
    works(log, "tea", int(midnight) - START_MS, 10)
    works(log, "tea", int(midnight) - START_MS - 1, 3)
    assert shown(log, first=TUESDAY).total.cost == 10


def test_a_helper_s_money_counts_for_its_chat_and_its_time_once() -> None:
    log = MadeUpLog()
    named(log, "tea", "Tea")
    works(log, "tea", MORNING, 10)
    parent = {"session_id": "tea", "run_id": f"run-tea-{MORNING}"}
    started = {"channel": "terminal", "mode": None, "parent": parent}
    log.add("helper", None, "session_started", started, at_ms=MORNING)
    works(log, "helper", MORNING, 5)
    found = shown(log)
    assert rows(found.things) == [("chat", "Tea", 15)]
    assert found.total.work_ms == 60_000


def test_a_list_stops_at_the_most_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(use_page, "MOST_ROWS", 2)
    found = shown(two_days())
    assert len(found.things) == 2
    assert found.total.cost == 1_562


def test_work_on_comments_is_one_row_of_its_own() -> None:
    log = MadeUpLog()
    for session, cost in (("one", 3), ("two", 4)):
        started = {"channel": COMMENT_CHANNEL, "mode": None}
        log.add(session, None, "session_started", started, at_ms=MORNING)
        works(log, session, MORNING, cost)
    found = shown(log)
    assert rows(found.things) == [("comments", None, 7)]
    assert rows(found.folders) == [("comments", None, 7)]
