"""The trace sink and the trace viewer's health check, at the address in force.

The service holds your settings, which a change through the link
replaces while it runs. These follow the address at each use, so spans
go to the trace viewer on the port you set without a restart.
"""

from collections.abc import Callable, Sequence

from lamplighter.ports import Failure, HealthCheck, Span, TracePlace, TraceSink


class _Built[T]:
    # The part built for the address in force, built again when it moves
    # and kept while it holds.
    __slots__ = ("_address", "_build", "_built")

    def __init__(self, address: Callable[[], str], build: Callable[[str], T]) -> None:
        self._address = address
        self._build = build
        first = address()
        self._built = (first, build(first))

    def now(self) -> T:
        address = self._address()
        if address != self._built[0]:
            self._built = (address, self._build(address))
        return self._built[1]


class SinkAtAddress:
    """A trace sink that sends each batch to the address in force. Satisfies TraceSink.

    Only the port can move, and only on this Mac, so whether a span leaves
    the Mac is the first sink's answer and never changes.
    """

    __slots__ = ("_built", "_leaves")

    def __init__(
        self, address: Callable[[], str], build: Callable[[str], TraceSink]
    ) -> None:
        """Send to `address()`, through a sink `build` makes for it."""
        self._built = _Built(address, build)
        self._leaves = self._built.now().leaves_this_mac

    @property
    def leaves_this_mac(self) -> bool:
        """Whether anything this sink sends can reach another machine."""
        return self._leaves

    async def export(self, spans: Sequence[Span], place: TracePlace) -> Failure | None:
        """Hand the store at the address in force spans of one chat."""
        return await self._built.now().export(spans, place)

    async def clear_other_places(
        self, trace_ids: Sequence[str], place: TracePlace
    ) -> Failure | None:
        """Have that store delete a chat's spans held at any place but this one."""
        return await self._built.now().clear_other_places(trace_ids, place)

    async def forget(self, chat_id: str) -> Failure | None:
        """Have the store at the address in force delete a chat's spans."""
        return await self._built.now().forget(chat_id)


class HealthAtAddress:
    """The trace viewer's health, asked at the address in force. A HealthCheck."""

    __slots__ = ("_built",)

    def __init__(
        self, address: Callable[[], str], build: Callable[[str], HealthCheck]
    ) -> None:
        """Ask at `address()`, through a check `build` makes for it."""
        self._built = _Built(address, build)

    async def health(self) -> Failure | None:
        """Say whether the trace viewer answers at the address in force now."""
        return await self._built.now().health()
