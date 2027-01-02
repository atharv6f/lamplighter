"""The memory test's wire: the service's probe and caps, the reader's last result."""

import dataclasses
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.app.code_place import CODE
from lamplighter.app.config import load_config
from lamplighter.app.link import LinkStores, WireSources
from lamplighter.app.link.wire_memory_test import (
    PROBE_SET,
    MemoryTestParts,
    wire_memory_test,
)
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.probe_set import load_probe_set
from lamplighter.app.service import RunningService
from tests.fake_clock import FakeClock
from tests.service_kit import REVISION

SETTINGS = Path(__file__).parents[2] / "lamplighter.toml"


def _sources(folder: Path, service: RunningService | None) -> WireSources:
    # The memory test's wire reads none of the stores the reader opens.
    unused = cast(Any, None)
    return WireSources(
        config=load_config(SETTINGS),
        settings_file=SETTINGS,
        folder=folder,
        clock=FakeClock(),
        code_revision=REVISION,
        stores=LinkStores(InMemoryEventLog({}, 200_000), *(unused,) * 6),
        configs=unused,
        rollout=unused,
        service=service,
    )


def _running(probe: object) -> RunningService:
    # Only the probe's parts, the day's caps and the act store are read
    # from the service.
    parts = SimpleNamespace(memory_probe=probe)
    opened = SimpleNamespace(acts="the act store")
    running = SimpleNamespace(parts=parts, opened=opened, caps="the day's caps")
    return cast(RunningService, running)


def test_the_service_gives_its_probe_caps_and_the_checkouts_made_up_set(
    tmp_path: Path,
) -> None:
    probe = object()
    parts = wire_memory_test(_sources(tmp_path, _running(probe)))
    assert parts.result_file == tmp_path / "memory" / "test_last.json"
    tester = parts.tester
    assert tester is not None
    assert tester.probe is probe
    assert tester.caps == "the day's caps"
    assert tester.acts == "the act store"
    config = load_config(SETTINGS)
    assert tester.probe_set == load_probe_set(CODE.files / PROBE_SET)
    assert tester.probe_set.made_up
    assert tester.config == config
    assert tester.scratch == tmp_path / "memory-test"


def test_a_service_with_no_probe_and_the_reader_read_the_last_result_only(
    tmp_path: Path,
) -> None:
    alone = MemoryTestParts(tmp_path / "memory" / "test_last.json", None)
    assert wire_memory_test(_sources(tmp_path, _running(None))) == alone
    assert wire_memory_test(_sources(tmp_path, None)) == alone


def test_a_probe_set_that_cannot_be_read_turns_the_test_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sources = _sources(tmp_path, _running(object()))
    files = tmp_path / "files"
    (files / PROBE_SET).parent.mkdir(parents=True)
    (files / PROBE_SET).write_text("not = [toml")
    place = dataclasses.replace(CODE, files=files)
    monkeypatch.setattr("lamplighter.app.link.wire_memory_test.CODE", place)
    parts = wire_memory_test(sources)
    assert parts == MemoryTestParts(tmp_path / "memory" / "test_last.json", None)


def test_the_wires_list_holds_the_memory_tests() -> None:
    assert wire_memory_test in WIRES
