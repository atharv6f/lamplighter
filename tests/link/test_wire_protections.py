"""The protections' wire: the screen in both processes, the drill in the service."""

import dataclasses
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.app.config import load_config
from lamplighter.app.link import LinkStores, OwnParts, WireSources
from lamplighter.app.link.wire_protections import DRILL_FOLDER, wire_protections
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.protection_drill import DrillPlayer
from lamplighter.app.service import RunningService
from tests.fake_clock import FakeClock
from tests.service_kit import REVISION
from tests.test_protection_drill import play

SETTINGS = Path(__file__).parents[2] / "lamplighter.toml"


def _sources(folder: Path, service: RunningService | None) -> WireSources:
    # The protections' wire reads none of the stores the reader opens.
    unused = cast(Any, None)
    return WireSources(
        config=load_config(SETTINGS),
        settings_file=SETTINGS,
        folder=folder,
        clock=FakeClock(),
        code_revision=REVISION,
        stores=LinkStores(
            InMemoryEventLog({}, 200_000), unused, unused, unused, unused, unused
        ),
        configs=unused,
        rollout=unused,
        service=service,
    )


def _running(probe: object) -> RunningService:
    # Only the throwaway stores' parts are read from the service.
    return cast(
        RunningService, SimpleNamespace(parts=SimpleNamespace(memory_probe=probe))
    )


def test_the_service_gives_the_drill_its_probe_player_and_folder(
    tmp_path: Path,
) -> None:
    probe = object()
    sources = dataclasses.replace(
        _sources(tmp_path, _running(probe)), built=OwnParts([DrillPlayer(play)])
    )
    parts = wire_protections(sources)
    assert parts.screen == sources.config.screen
    assert parts.drill is not None
    assert parts.drill.probe is probe
    assert parts.drill.play is play
    assert parts.drill.config is sources.config
    assert parts.drill.scratch == tmp_path / DRILL_FOLDER


def test_the_reader_has_the_screen_and_no_drill(tmp_path: Path) -> None:
    sources = dataclasses.replace(
        _sources(tmp_path, None), built=OwnParts([DrillPlayer(play)])
    )
    parts = wire_protections(sources)
    assert parts.screen == sources.config.screen
    assert parts.drill is None


def test_a_service_given_no_player_has_no_drill(tmp_path: Path) -> None:
    assert wire_protections(_sources(tmp_path, _running(object()))).drill is None


def test_a_service_built_with_no_throwaway_stores_has_no_drill(
    tmp_path: Path,
) -> None:
    sources = dataclasses.replace(
        _sources(tmp_path, _running(None)), built=OwnParts([DrillPlayer(play)])
    )
    assert wire_protections(sources).drill is None


def test_the_wire_is_one_of_the_links_wires() -> None:
    assert wire_protections in WIRES
