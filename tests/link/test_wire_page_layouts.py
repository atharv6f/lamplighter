"""The pages that wait for the app count on somebody listening on the owner link."""

import asyncio
import dataclasses
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.powerpoint import PowerPointFile
from lamplighter.adapters.slides import AppSlidesLayout
from lamplighter.app.config import load_config
from lamplighter.app.link.own_parts import OwnParts, WireSources
from lamplighter.app.link.wire_artifact_files import wire_artifact_files
from lamplighter.app.link.wire_page_layouts import wire_page_layouts
from lamplighter.app.service import RunningService
from lamplighter.app.slides_files import SlidesFiles
from lamplighter.core.page_layouts import PageLayouts
from lamplighter.ports import Failure
from tests.fake_clock import FakeClock

SETTINGS = Path(__file__).parents[2] / "lamplighter.toml"
ARTIFACT = "a-00000000000a"


class Hub:
    """The part of the signal hub the wire uses: who listens, and what they hear."""

    def __init__(self) -> None:
        """Start with nobody listening."""
        self.listeners = 0
        self.told: list[tuple[str, ...]] = []

    def collections_changed(self, names: tuple[str, ...]) -> None:
        """Note what was told."""
        self.told.append(names)


def sources(hub: Hub, waits: PageLayouts) -> WireSources:
    """Give what the wire builds from, on a service with this hub."""
    # The wire reads no store and no config.
    unused = cast(Any, None)
    opened = SimpleNamespace(signals=hub)
    return WireSources(
        config=load_config(SETTINGS),
        settings_file=SETTINGS,
        folder=SETTINGS.parent,
        clock=FakeClock(),
        code_revision="made-up",
        stores=unused,
        configs=unused,
        rollout=unused,
        service=cast(RunningService, SimpleNamespace(opened=opened)),
        built=OwnParts([waits]),
    )


def test_a_page_waits_only_while_somebody_listens_and_they_are_told() -> None:
    hub, waits = Hub(), PageLayouts(CountingIds("w"), wait_s=0.01)
    assert wire_page_layouts(sources(hub, waits)) is waits
    alone = asyncio.run(waits.measured(ARTIFACT, 1, None))
    assert isinstance(alone, Failure)
    assert (alone.kind, hub.told) == ("unavailable", [])
    hub.listeners = 1
    heard = asyncio.run(waits.measured(ARTIFACT, 1, None))
    assert isinstance(heard, Failure)
    # Once when the page starts to wait, and once when it stops.
    assert (heard.kind, hub.told) == ("timeout", [("page_layouts",)] * 2)


def test_the_reader_has_no_page_to_wait_for() -> None:
    of_the_service = sources(Hub(), PageLayouts(CountingIds("w")))
    reader = dataclasses.replace(of_the_service, service=None)
    assert wire_page_layouts(reader) is None
    assert (
        wire_page_layouts(dataclasses.replace(of_the_service, built=OwnParts([])))
        is None
    )


def test_slides_become_a_powerpoint_file_only_where_the_app_can_be_asked() -> None:
    waits = PageLayouts(CountingIds("w"), wait_s=0.01)
    files = SlidesFiles(AppSlidesLayout(waits.measured), PowerPointFile())
    with_slides = dataclasses.replace(sources(Hub(), waits), built=OwnParts([files]))
    makers = wire_artifact_files(with_slides)
    assert makers is not None
    assert list(makers.by_type) == [("slides", "powerpoint")]
    assert wire_artifact_files(sources(Hub(), waits)) is None
