"""A base served on the training port, with an adapter or alone, for a piece of work."""

import asyncio
from pathlib import Path

import pytest

from lamplighter.app.training_server import (
    AT_ONCE,
    Served,
    on_port,
    on_training_port,
)
from lamplighter.core import TRAINING_PORT
from lamplighter.ports import Failure, Screen
from tests.fake_clock import FakeClock
from tests.server_kit import Port

WEIGHTS = "1" * 64
ADAPTER = "2" * 64


def test_a_fit_is_served_with_its_adapter_and_stopped_after_the_work(
    tmp_path: Path,
) -> None:
    port = Port(tmp_path)
    served = Served(WEIGHTS, ADAPTER, 1001)

    async def work(screen: Screen) -> str:
        assert port.still_running()
        return "done"

    found = asyncio.run(on_training_port(served, port.server, FakeClock(), work))
    assert found == "done"
    # The screen sends to the server started for it, at its concurrency.
    assert port.entered == [(served, TRAINING_PORT, AT_ONCE)]
    assert port.words.read_text().split() == [
        str(TRAINING_PORT),
        WEIGHTS,
        ADAPTER,
        str(AT_ONCE),
    ]
    assert not port.still_running()


def test_any_port_and_concurrency_can_be_served(tmp_path: Path) -> None:
    port = Port(tmp_path)
    served = Served(WEIGHTS, ADAPTER, 1001)

    async def work(screen: Screen) -> str:
        return "done"

    found = asyncio.run(on_port(9944, 2, served, port.server, FakeClock(), work))
    assert found == "done"
    assert port.entered == [(served, 9944, 2)]
    assert port.words.read_text().split() == ["9944", WEIGHTS, ADAPTER, "2"]
    assert not port.still_running()


def test_a_base_alone_is_served_with_no_adapter(tmp_path: Path) -> None:
    port = Port(tmp_path)

    async def work(screen: Screen) -> None:
        return None

    served = Served(WEIGHTS, None, 1001)
    assert asyncio.run(on_training_port(served, port.server, FakeClock(), work)) is None
    assert port.words.read_text().split()[2] == "none"


def test_work_that_raises_still_stops_the_server(tmp_path: Path) -> None:
    port = Port(tmp_path)

    async def work(screen: Screen) -> None:
        raise KeyboardInterrupt

    served = Served(WEIGHTS, ADAPTER, 1001)
    with pytest.raises(KeyboardInterrupt):
        asyncio.run(on_training_port(served, port.server, FakeClock(), work))
    assert not port.still_running()


def test_a_server_that_never_scores_is_refused_and_the_work_not_done(
    tmp_path: Path,
) -> None:
    port = Port(tmp_path, failing=True)
    done: list[Screen] = []

    async def work(screen: Screen) -> None:
        done.append(screen)

    served = Served(WEIGHTS, ADAPTER, 1001)
    found = asyncio.run(on_training_port(served, port.server, FakeClock(), work))
    assert isinstance(found, Failure)
    assert "gave no score" in found.message
    assert done == []
    assert not port.still_running()
