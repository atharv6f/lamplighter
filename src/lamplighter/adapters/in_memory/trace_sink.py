"""A trace store kept in memory, for tests. It keeps the first copy of each span."""

from collections.abc import Sequence

from lamplighter.ports import Failure, Span, TracePlace


class InMemoryTraceSink:
    """Keeps each span id's first copy, in the order it came. Satisfies TraceSink.

    One that leaves this Mac keeps nothing, as the port promises.

    A test can make the next export fail with a failure of its choosing, and
    can read what is held and how many copies of each id arrived.
    """

    def __init__(self, leaves_this_mac: bool = False) -> None:
        self._leaves_this_mac = leaves_this_mac
        self._held: dict[str, Span] = {}
        self._places: dict[str, TracePlace] = {}
        self._copies: dict[str, int] = {}
        self._next_failure: Failure | None = None

    @property
    def leaves_this_mac(self) -> bool:
        """Whether anything this sink sends can reach another machine."""
        return self._leaves_this_mac

    @property
    def held(self) -> tuple[Span, ...]:
        """Every span kept, the first copy of each id, in the order it came."""
        return tuple(self._held.values())

    @property
    def places(self) -> dict[str, TracePlace]:
        """Where each trace is filed, by its id."""
        return dict(self._places)

    @property
    def copies(self) -> dict[str, int]:
        """How many times each span id arrived."""
        return dict(self._copies)

    def fail_next(self, failure: Failure) -> None:
        """Make the next call, but an export of no spans, change nothing and fail."""
        self._next_failure = failure

    def empty(self) -> None:
        """Forget every span, as a trace store that was emptied by hand."""
        self._held.clear()
        self._places.clear()
        self._copies.clear()

    async def export(self, spans: Sequence[Span], place: TracePlace) -> Failure | None:
        """Keep each span whose id is new, or fail as the test asked."""
        if not spans:
            return None
        failed = self._refused()
        if failed is not None:
            return failed
        for span in spans:
            self._places.setdefault(span.trace_id, place)
            self._held.setdefault(span.span_id, span)
            self._copies[span.span_id] = self._copies.get(span.span_id, 0) + 1
        return None

    async def clear_other_places(
        self, trace_ids: Sequence[str], place: TracePlace
    ) -> Failure | None:
        """Drop each chat one of the traces is held in anywhere but at `place`."""
        failed = self._refused()
        if failed is not None:
            return failed
        held_at = {self._places[each] for each in trace_ids if each in self._places}
        self._drop(held_at - {place})
        return None

    async def forget(self, chat_id: str) -> Failure | None:
        """Drop every span filed for the chat, or fail as the test asked."""
        failed = self._refused()
        if failed is not None:
            return failed
        self._drop({at for at in self._places.values() if at.chat_id == chat_id})
        return None

    def _drop(self, places: set[TracePlace]) -> None:
        self._places = {k: at for k, at in self._places.items() if at not in places}
        self._held = {
            span_id: span
            for span_id, span in self._held.items()
            if span.trace_id in self._places
        }

    def _refused(self) -> Failure | None:
        if self._leaves_this_mac:
            return Failure(
                kind="denied",
                effect="none",
                message="This trace store is not on this Mac. Nothing was sent.",
                source="TraceSink/in_memory",
            )
        failed, self._next_failure = self._next_failure, None
        return failed
