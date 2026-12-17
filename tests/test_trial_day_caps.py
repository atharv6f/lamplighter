"""The trial sessions' check that this day's caps leave the trial room to run."""

import asyncio
import dataclasses
import sqlite3
from pathlib import Path

import pytest

import scripts.trial.__main__ as trial_main
from lamplighter.adapters.sqlite import SqliteEventLog, open_database
from lamplighter.app.config import Config, load_config
from lamplighter.app.owner import OWNER_FILE
from lamplighter.core.event_types import MODEL_RESPONSE
from lamplighter.ports import RUN_STARTED, Failure, NewEvent, utc_text
from scripts.trial.day_caps import STATE_FILE, NoRoom, after_midnight, day_cap_reached
from scripts.trial.macos import Ran
from tests.fake_clock import START, FakeClock
from tests.in_use_kit import in_use_of

LOCAL_SETTINGS = Path(__file__).resolve().parents[1] / "trial-local.toml"
TODAY = utc_text(START)
YESTERDAY = "2026-11-25T23:59:59.000Z"
# A cap of one dollar and of three runs.
DOLLARS = 1.0
RUNS = 3


def config_on(store: Path) -> Config:
    config = load_config(LOCAL_SETTINGS)
    return dataclasses.replace(
        config,
        store=dataclasses.replace(config.store, dir=str(store)),
        service=dataclasses.replace(
            config.service, daily_dollars=DOLLARS, daily_runs=RUNS
        ),
    )


def reply(at: str, micro_dollars: int) -> NewEvent:
    return NewEvent(MODEL_RESPONSE, 1, {"cost_micro_dollars": micro_dollars}, at, "r1")


def started(at: str) -> NewEvent:
    return NewEvent(RUN_STARTED, 1, {"trigger": "message"}, at, "r1")


def saved(store: Path, *events: NewEvent) -> Path:
    """Save `events` in one session of a new store in `store`."""
    store.mkdir()
    connection = open_database(store / STATE_FILE, 5.0)
    assert not isinstance(connection, Failure)
    try:
        log = SqliteEventLog(connection, {}, 100_000)
        place = asyncio.run(log.append("sess-a", events, 0))
        assert not isinstance(place, Failure)
    finally:
        connection.close()
    return store


def test_a_store_not_made_yet_has_room(tmp_path: Path) -> None:
    assert day_cap_reached(config_on(tmp_path / "store"), FakeClock()) is None


def test_a_spend_below_the_cap_has_room(tmp_path: Path) -> None:
    store = saved(tmp_path / "store", reply(TODAY, 600_000), reply(TODAY, 399_999))
    assert day_cap_reached(config_on(store), FakeClock()) is None


def test_a_spend_at_the_cap_has_none(tmp_path: Path) -> None:
    store = saved(tmp_path / "store", reply(TODAY, 600_000), reply(TODAY, 400_000))
    assert day_cap_reached(config_on(store), FakeClock()) == NoRoom(
        "The trial has spent $1.00 this UTC day, and its cap is $1.00:"
        " each run would end at once, with no model call.",
        after_midnight("UTC"),
    )


def test_the_spend_of_the_day_before_is_not_counted(tmp_path: Path) -> None:
    store = saved(tmp_path / "store", reply(YESTERDAY, 2_000_000))
    assert day_cap_reached(config_on(store), FakeClock()) is None


def test_the_runs_below_the_cap_have_room(tmp_path: Path) -> None:
    store = saved(tmp_path / "store", started(TODAY), started(TODAY))
    assert day_cap_reached(config_on(store), FakeClock()) is None


def test_the_runs_at_the_cap_have_none(tmp_path: Path) -> None:
    # The service lets the third run start and stops the fourth, which is
    # the session's first.
    events = (started(TODAY), started(TODAY), started(TODAY))
    store = saved(tmp_path / "store", *events)
    assert day_cap_reached(config_on(store), FakeClock()) == NoRoom(
        "The trial has started 3 runs this UTC day, its cap:"
        " each run would end at once, with no model call.",
        after_midnight("UTC"),
    )


def test_a_store_that_cannot_be_read_has_none(tmp_path: Path) -> None:
    store = tmp_path / "store"
    store.mkdir()
    (store / STATE_FILE).write_text("not a store")
    reached = day_cap_reached(config_on(store), FakeClock())
    assert reached is not None
    assert reached.why.startswith("The trial's store could not be read: ")
    assert reached.fix is None


def test_a_store_at_an_older_layout_says_the_service_must_bring_it_up(
    tmp_path: Path,
) -> None:
    # Only the service may change the store, so the check says why it
    # cannot tell, and never that the cap is reached.
    store = saved(tmp_path / "store", reply(TODAY, 1))
    with sqlite3.connect(store / STATE_FILE) as connection:
        connection.execute("PRAGMA user_version = 1")
    connection.close()
    reached = day_cap_reached(config_on(store), FakeClock())
    assert reached is not None
    assert "older than this code's" in reached.why
    assert "Start the service or a chat once" in reached.why
    assert reached.fix is None


def test_an_empty_store_file_has_room(tmp_path: Path) -> None:
    # What a first start that died before making the store leaves behind.
    store = tmp_path / "store"
    store.mkdir()
    (store / STATE_FILE).touch()
    assert day_cap_reached(config_on(store), FakeClock()) is None


def test_a_log_that_cannot_be_read_has_none(tmp_path: Path) -> None:
    store = saved(tmp_path / "store", reply(TODAY, 1))
    with sqlite3.connect(store / STATE_FILE) as connection:
        connection.execute("UPDATE events SET payload = 'not json'")
    connection.close()
    reached = day_cap_reached(config_on(store), FakeClock())
    assert reached is not None
    assert reached.why.startswith("The trial's spend today could not be read: ")
    assert reached.fix is None


@pytest.mark.parametrize(
    ("arguments", "settings"),
    [
        (["kills"], trial_main.LOCAL_SETTINGS),
        (["attended"], trial_main.SETTINGS),
        (["soak", "--footprint-field", "total footprint"], trial_main.LOCAL_SETTINGS),
        (["first-reply"], trial_main.LOCAL_SETTINGS),
        (["safety"], trial_main.SETTINGS),
    ],
)
def test_a_session_does_nothing_on_a_day_with_no_room(
    arguments: list[str],
    settings: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    store = saved(tmp_path / "store", reply(TODAY, 1_000_000))

    def nothing_runs(line: list[str], _timeout_s: float) -> Ran:
        raise AssertionError(f"the session ran {line}")

    def loaded(_settings: Path) -> Config:
        return config_on(store)

    monkeypatch.setattr(trial_main, "load_config", loaded)
    monkeypatch.setattr(trial_main, "in_use_wrong", in_use_of(settings))
    monkeypatch.setattr(trial_main, "SystemClock", FakeClock)
    monkeypatch.setattr(trial_main, "run_command", nothing_runs)
    assert trial_main.main(arguments) == 1
    printed = capsys.readouterr().out
    assert "FAIL  daily cap: The trial has spent $1.00 this UTC day" in printed
    assert f"To fix: {after_midnight('UTC')}" in printed
    # No report, jobs file or anything else beside the store's own files.
    assert {path.name for path in store.iterdir()} <= {
        STATE_FILE,
        f"{STATE_FILE}-wal",
        f"{STATE_FILE}-shm",
    }


def test_a_day_that_turns_at_your_midnight_counts_from_it(tmp_path: Path) -> None:
    # The clock reads 07:35 UTC on 26 November, 23:35 on the 25th in Los
    # Angeles, so the spend of an hour before midnight UTC is that day's.
    store = saved(tmp_path / "store", reply(YESTERDAY, 1_000_000))
    (store / OWNER_FILE).write_text(
        'v = 2\nzone = "America/Los_Angeles"\nday_follows_zone = true\n'
    )
    assert day_cap_reached(config_on(store), FakeClock()) == NoRoom(
        "The trial has spent $1.00 this day in America/Los_Angeles, and its cap"
        " is $1.00: each run would end at once, with no model call.",
        "start the session after midnight, America/Los_Angeles time, when the"
        " day starts again.",
    )
