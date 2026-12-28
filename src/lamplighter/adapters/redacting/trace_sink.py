"""A trace sink that scrubs the secrets in use out of every span it sends."""

from collections.abc import Sequence

from lamplighter.adapters.redacting.forms import Redaction
from lamplighter.ports import Failure, Span, TracePlace, TraceSink, from_plain, to_plain

_STORE = "trace store"


class RedactingTraceSink:
    """Scrubs each span, its content included, then sends it. Satisfies TraceSink.

    A span is made from a log and blobs that were scrubbed as they were
    saved. One saved before a secret was known may still hold it, and the
    trace store keeps what it is given, so each span is scrubbed once more
    with the secrets known now.
    """

    def __init__(self, inner: TraceSink, redaction: Redaction) -> None:
        """Send to `inner`, with the forms of `redaction` taken out."""
        self._inner = inner
        self._redaction = redaction

    @property
    def leaves_this_mac(self) -> bool:
        """Whether anything `inner` sends can reach another machine."""
        return self._inner.leaves_this_mac

    async def export(self, spans: Sequence[Span], place: TracePlace) -> Failure | None:
        """Hand `inner` the batch, every text of every span and its place scrubbed."""
        clean_place = self._scrubbed(TracePlace, place)
        if isinstance(clean_place, Failure):
            return clean_place
        scrubbed: list[Span] = []
        for span in spans:
            clean = self._scrubbed(Span, span)
            if isinstance(clean, Failure):
                return clean
            scrubbed.append(clean)
        return await self._inner.export(scrubbed, clean_place)

    async def clear_other_places(
        self, trace_ids: Sequence[str], place: TracePlace
    ) -> Failure | None:
        """Have `inner` clear the chat's other places. This one is said scrubbed."""
        clean = self._scrubbed(TracePlace, place)
        if isinstance(clean, Failure):
            return clean
        return await self._inner.clear_other_places(trace_ids, clean)

    async def forget(self, chat_id: str) -> Failure | None:
        """Have `inner` delete the chat's spans. An id holds no secret."""
        return await self._inner.forget(chat_id)

    def _scrubbed[T: (Span, TracePlace)](self, kind: type[T], value: T) -> T | Failure:
        whole = to_plain(value)
        assert isinstance(whole, dict)
        clean = self._redaction.json(_STORE, whole)
        if isinstance(clean, Failure):
            return clean
        return value if clean is whole else from_plain(kind, dict(clean))
