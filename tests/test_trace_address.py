"""Where spans go and where the trace viewer listens, on your port when you set one."""

import asyncio
from collections.abc import Sequence
from dataclasses import replace

from lamplighter.adapters.in_memory import InMemoryTraceSink
from lamplighter.app.trace_address import trace_url, viewer_port
from lamplighter.app.trace_parts import HealthAtAddress, SinkAtAddress
from lamplighter.ports import SESSION_ATTRIBUTE, Failure, Span
from tests.test_phoenix_sink import made_span
from tests.trace_place_kit import PLACE

SETTING = "http://127.0.0.1:6006"


def test_with_no_port_of_yours_the_setting_is_the_address() -> None:
    assert trace_url(SETTING, None) == SETTING
    assert viewer_port(SETTING, None) == 6006


def test_your_port_moves_the_address_on_this_mac() -> None:
    assert trace_url(SETTING, 7007) == "http://127.0.0.1:7007"
    assert trace_url(SETTING + "/", 7007) == "http://127.0.0.1:7007"
    assert viewer_port(SETTING, 7007) == 7007


def test_your_port_never_moves_an_address_off_this_mac() -> None:
    # A sink on that address refuses every span, so no port brings the
    # spans back to this Mac unasked, and no viewer here is named.
    elsewhere = "https://traces.example:7003"
    assert trace_url(elsewhere, 7007) == elsewhere
    assert viewer_port(elsewhere, 7007) is None


class Built:
    """Builds a sink for each address, and keeps the addresses asked for."""

    def __init__(self) -> None:
        self.addresses: list[str] = []
        self.sinks: dict[str, InMemoryTraceSink] = {}

    def __call__(self, address: str) -> InMemoryTraceSink:
        self.addresses.append(address)
        sink = self.sinks[address] = InMemoryTraceSink()
        return sink


def spans() -> Sequence[Span]:
    span = made_span(1)
    return [replace(span, attributes={SESSION_ATTRIBUTE: "sess-a"})]


def test_a_sink_sends_to_the_address_in_force_and_builds_once_for_each_move() -> None:
    address, built = ["http://127.0.0.1:6006"], Built()
    sink = SinkAtAddress(lambda: address[0], built)
    assert asyncio.run(sink.export(spans(), PLACE)) is None
    assert asyncio.run(sink.export(spans(), PLACE)) is None
    address[0] = "http://127.0.0.1:7007"
    assert asyncio.run(sink.export(spans(), PLACE)) is None
    assert built.addresses == ["http://127.0.0.1:6006", "http://127.0.0.1:7007"]
    assert len(built.sinks["http://127.0.0.1:7007"].held) == 1
    assert asyncio.run(sink.forget("sess-a")) is None
    assert built.sinks["http://127.0.0.1:7007"].held == ()
    assert len(built.sinks["http://127.0.0.1:6006"].held) == 1
    assert not sink.leaves_this_mac


class Answers:
    """A health check that says which address it was built for."""

    def __init__(self, address: str) -> None:
        self.address = address

    async def health(self) -> Failure | None:
        return Failure(
            kind="unavailable", effect="none", message=self.address, source="test"
        )


def test_the_health_is_asked_at_the_address_in_force() -> None:
    address = ["http://127.0.0.1:6006"]
    check = HealthAtAddress(lambda: address[0], Answers)
    first = asyncio.run(check.health())
    address[0] = "http://127.0.0.1:7007"
    moved = asyncio.run(check.health())
    assert isinstance(first, Failure) and first.message == "http://127.0.0.1:6006"
    assert isinstance(moved, Failure) and moved.message == "http://127.0.0.1:7007"


def test_whether_spans_leave_the_mac_is_the_first_sink_s_answer() -> None:
    # The port moves only on this Mac, so the answer never changes: a
    # later sink's own answer is never read.
    address = ["first"]
    sinks = {"first": InMemoryTraceSink(True), "moved": InMemoryTraceSink(False)}
    sink = SinkAtAddress(lambda: address[0], sinks.__getitem__)
    address[0] = "moved"
    assert asyncio.run(sink.export(spans(), PLACE)) is None
    assert sink.leaves_this_mac
