"""The line each service screen server starts with, from the configs it serves."""

import argparse
import asyncio
import dataclasses
from collections.abc import Sequence
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryConfigStore, InMemoryRolloutLedger
from lamplighter.app import main
from lamplighter.app.config import read_place
from lamplighter.app.config_record import refused_config
from lamplighter.app.launchd import Ran
from lamplighter.app.screen_commands import add_screen_parts, screen_command
from lamplighter.app.served_screens import Screens, agent_line, served_screens
from lamplighter.app.single_instance import lock_store
from lamplighter.core import OFF, ScreenSettings, field_line
from lamplighter.ports import Failure, JsonObject
from tests.config_kit import made_up_record, settings_file
from tests.rollout_kit import candidate, gate_passed, override
from tests.settings_text import GOOD, with_local
from tests.test_screen_commands import made_up_parts
from tests.test_screen_settings import ON, SCREEN_ON

OTHER_ADAPTER = "3" * 64


def test_the_active_server_serves_the_active_config_s_screen() -> None:
    line = field_line("active", SCREEN_ON, None)
    assert line == f"9941 {'1' * 64} {'2' * 64} 4"


def test_a_screen_that_is_off_or_missing_is_not_served() -> None:
    off = dataclasses.replace(SCREEN_ON, enabled=False)
    assert field_line("active", off, None) == OFF
    assert field_line("active", None, SCREEN_ON) == OFF
    assert field_line("candidate", SCREEN_ON, None) == OFF
    assert field_line("candidate", SCREEN_ON, off) == OFF


def test_the_candidate_server_serves_only_what_the_active_one_does_not() -> None:
    changed = dataclasses.replace(
        SCREEN_ON, adapter_sha256=OTHER_ADAPTER, concurrency=2
    )
    assert field_line("candidate", SCREEN_ON, changed) == (
        f"9942 {'1' * 64} {OTHER_ADAPTER} 2"
    )
    # The same base and adapter, at another threshold: one server serves both.
    same = dataclasses.replace(SCREEN_ON, threshold_ppm=900_000)
    assert field_line("candidate", SCREEN_ON, same) == OFF
    # With the active screen off, the candidate's is served on its own port.
    off = dataclasses.replace(SCREEN_ON, enabled=False)
    assert field_line("candidate", off, SCREEN_ON) == f"9942 {'1' * 64} {'2' * 64} 4"
    assert field_line("candidate", None, SCREEN_ON) == f"9942 {'1' * 64} {'2' * 64} 4"


def stored(tmp_path: Path, configs: InMemoryConfigStore, text: str) -> str:
    put = asyncio.run(configs.put(made_up_record(tmp_path, text)))
    assert isinstance(put, str)
    return put


def test_the_screens_are_read_from_the_active_config_and_the_candidate(
    tmp_path: Path,
) -> None:
    ledger = InMemoryRolloutLedger()
    configs = InMemoryConfigStore(refused_config)
    place = read_place(settings_file(tmp_path / "place"))
    assert asyncio.run(served_screens(ledger, configs, place)) == (None, None)
    active = stored(tmp_path / "active", configs, GOOD)
    asyncio.run(ledger.append(override(active, None)))
    found = asyncio.run(served_screens(ledger, configs, place))
    assert isinstance(found, tuple)
    assert isinstance(found[0], ScreenSettings) and not found[0].enabled
    assert found[1] is None
    screened = stored(tmp_path / "candidate", configs, GOOD + ON)
    for row in (candidate(screened, active), gate_passed(screened, active)):
        asyncio.run(ledger.append(row))
    found = asyncio.run(served_screens(ledger, configs, place))
    assert isinstance(found, tuple) and isinstance(found[1], ScreenSettings)
    assert (found[1].enabled, found[1].adapter_sha256) == (True, "2" * 64)


def test_a_config_the_store_cannot_give_is_a_failure_in_its_own_place(
    tmp_path: Path,
) -> None:
    ledger = InMemoryRolloutLedger()
    configs = InMemoryConfigStore(refused_config)
    active = stored(tmp_path / "active", configs, GOOD + ON)
    asyncio.run(ledger.append(override(active, None)))
    asyncio.run(ledger.append(candidate("4" * 64, active)))
    asyncio.run(ledger.append(gate_passed("4" * 64, active)))
    place = read_place(settings_file(tmp_path / "place"))
    found = asyncio.run(served_screens(ledger, configs, place))
    assert isinstance(found, tuple)
    assert found[0] is not None and not isinstance(found[0], Failure)
    assert isinstance(found[1], Failure)


def test_a_config_that_cannot_run_here_is_a_failure_not_a_raise(
    tmp_path: Path,
) -> None:
    def took(record: JsonObject) -> None:
        del record

    # A store that takes any record, so one no config would be is there.
    configs = InMemoryConfigStore(took)
    put = asyncio.run(configs.put({"settings": "made-up, not a table"}))
    assert isinstance(put, str)
    ledger = InMemoryRolloutLedger()
    asyncio.run(ledger.append(override(put, None)))
    place = read_place(settings_file(tmp_path))
    found = asyncio.run(served_screens(ledger, configs, place))
    assert isinstance(found, tuple) and isinstance(found[0], Failure)
    assert found[0].message.startswith(f"The config {put} cannot run here: ")


def test_the_service_serves_the_screen_of_a_model_added_while_it_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[str] = []

    def launchctl(line: Sequence[str], *_: object) -> Ran:
        started.append(line[-1])
        return Ran(0, "")

    monkeypatch.setattr(main, "run_program", launchctl)
    # The made-up settings keep the service's files in the home folder, where a real
    # service may have its own.
    monkeypatch.setenv("HOME", str(tmp_path))
    settings = settings_file(tmp_path / "service")
    place = read_place(settings)
    watching = main.screen_agents(settings, place)
    # The model is put in the settings, then a config that starts on it is in use.
    text = with_local() + ON
    settings.write_text(text)
    record = made_up_record(tmp_path / "made", text)
    config = asyncio.run(main.config_store(place.store.dir).put(record))
    assert isinstance(config, str)
    ledger = main.rollout_ledger(place.store.dir)
    asyncio.run(ledger.append(override(config, None)))
    asyncio.run(watching(0.0))
    assert [agent.rsplit(".", 1)[-1] for agent in started] == [
        "screen",
        "screen-candidate",
    ]


def test_each_agent_s_line_needs_only_what_it_serves() -> None:
    unread = Failure("unavailable", "none", "The made-up config is not there.", "t")
    # A candidate that cannot be read leaves the active line as it is.
    assert agent_line("active", (SCREEN_ON, unread)) == field_line(
        "active", SCREEN_ON, None
    )
    assert agent_line("candidate", (SCREEN_ON, unread)) == unread
    # The candidate's line needs the active one's: without it, it might
    # serve what the active server already serves.
    assert agent_line("active", (unread, SCREEN_ON)) == unread
    assert agent_line("candidate", (unread, SCREEN_ON)) == unread
    assert agent_line("candidate", (SCREEN_ON, SCREEN_ON)) == OFF
    assert agent_line("candidate", (None, SCREEN_ON)) == (
        f"9942 {'1' * 64} {'2' * 64} 4"
    )


def test_the_field_command_prints_the_line_without_the_lock_or_a_sweep(
    tmp_path: Path,
) -> None:
    def never() -> Failure | None:
        raise AssertionError("the field command runs no sweep")

    screens: Screens = (SCREEN_ON, None)
    parts, out, errors = made_up_parts(tmp_path)
    parts = dataclasses.replace(parts, read_screens=lambda: screens, sweep=never)
    # Another screen command holds the lock: the agent's line comes anyway.
    assert lock_store(parts.home) is not None
    parser = argparse.ArgumentParser()
    add_screen_parts(parser)
    assert screen_command(parser.parse_args(["field", "--for", "active"]), parts) == 0
    assert (
        screen_command(parser.parse_args(["field", "--for", "candidate"]), parts) == 0
    )
    assert out.getvalue().splitlines() == [f"9941 {'1' * 64} {'2' * 64} 4", OFF]
    assert errors.getvalue() == ""


def test_a_field_whose_own_config_fails_prints_why_and_the_other_its_line(
    tmp_path: Path,
) -> None:
    refused = Failure("unavailable", "none", "The candidate is not there.", "test")
    screens: Screens = (SCREEN_ON, refused)
    parts, out, errors = made_up_parts(tmp_path)
    parts = dataclasses.replace(parts, read_screens=lambda: screens)
    for serving in ("active", "candidate"):
        words = argparse.Namespace(action="field", serving=serving)
        screen_command(words, parts)
    assert out.getvalue() == f"9941 {'1' * 64} {'2' * 64} 4\n"
    assert errors.getvalue() == "The candidate is not there.\n"
    words = argparse.Namespace(action="field", serving="candidate")
    assert screen_command(words, parts) == 1


def test_a_field_whose_store_fails_prints_why(tmp_path: Path) -> None:
    refused = Failure("unavailable", "none", "The store is not there.", "test")
    parts, out, errors = made_up_parts(tmp_path)
    parts = dataclasses.replace(parts, read_screens=lambda: refused)
    words = argparse.Namespace(action="field", serving="active")
    assert screen_command(words, parts) == 1
    assert (out.getvalue(), errors.getvalue()) == ("", "The store is not there.\n")
