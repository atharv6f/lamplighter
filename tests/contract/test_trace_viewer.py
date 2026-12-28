"""The promises of the trace viewer port, checked on every viewer."""

import asyncio
import tempfile
from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any

import httpx
import pytest

from lamplighter.adapters.in_memory import InMemoryTraceViewer
from lamplighter.adapters.phoenix import PhoenixSink, PhoenixViewer
from lamplighter.adapters.system_clock import SystemClock
from lamplighter.ports import SESSION_ATTRIBUTE, Failure, Span
from tests.phoenix_process import running_phoenix
from tests.phoenix_stand_in import stand_in

SENT, NOT_SENT = "a" * 16, "b" * 16

# Asks the viewer whether it holds a span id.
type Holds = Callable[[str], bool | Failure]


def in_memory() -> Generator[Holds]:
    viewer = InMemoryTraceViewer()
    viewer.held.add(SENT)
    yield lambda span_id: asyncio.run(viewer.holds(span_id))


def _phoenix_with_the_span(url: str) -> Holds:
    async def sent() -> Failure | None:
        async with httpx.AsyncClient(trust_env=False) as http:
            return await PhoenixSink(url, "lamplighter", http, SystemClock()).export(
                [_span()]
            )

    async def holds(span_id: str) -> bool | Failure:
        async with httpx.AsyncClient(trust_env=False) as http:
            return await PhoenixViewer(url, http).holds(span_id)

    assert asyncio.run(sent()) is None
    return lambda span_id: asyncio.run(holds(span_id))


def phoenix() -> Generator[Holds]:
    with stand_in() as server:
        yield _phoenix_with_the_span(server.url)


def real_phoenix() -> Generator[Holds]:
    with (
        tempfile.TemporaryDirectory() as folder,
        running_phoenix(Path(folder) / "phoenix") as made,
    ):
        yield _phoenix_with_the_span(made.url)


def _span() -> Span:
    return Span(
        trace_id="0e9989490d36bd20896dd8df2ee81290",
        span_id=SENT,
        parent_id=None,
        name="chat message",
        kind="run",
        start_ms=1_795_678_512_100,
        duration_ms=250,
        error=None,
        attributes={SESSION_ATTRIBUTE: "sess-a"},
    )


VIEWERS: list[Any] = [
    pytest.param(in_memory, id="in_memory"),
    pytest.param(phoenix, id="phoenix_stand_in"),
    # A real Phoenix is started for each test, so the default run leaves it out.
    pytest.param(real_phoenix, id="real_phoenix", marks=pytest.mark.phoenix),
]


@pytest.fixture(params=VIEWERS)
def holds(request: pytest.FixtureRequest) -> Generator[Holds]:
    yield from request.param()


def test_a_viewer_holds_a_span_it_was_sent_and_no_other(holds: Holds) -> None:
    assert holds(SENT) is True
    assert holds(NOT_SENT) is False
