"""A trace sink that scrubs the secrets in use out of every span it sends."""

from collections.abc import Sequence

from lamplighter.adapters.redacting.forms import Redaction
from lamplighter.ports import Failure, Span, TraceSink, from_plain, to_plain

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

    async def export(self, spans: Sequence[Span]) -> Failure | None:
        """Hand `inner` the batch, every text of every span scrubbed."""
        scrubbed: list[Span] = []
        for span in spans:
            whole = to_plain(span)
            assert isinstance(whole, dict)
            clean = self._redaction.json(_STORE, whole)
            if isinstance(clean, Failure):
                return clean
            scrubbed.append(span if clean is whole else from_plain(Span, dict(clean)))
        return await self._inner.export(scrubbed)

    async def forget(self, session_id: str) -> Failure | None:
        """Have `inner` delete the session's spans. An id holds no secret."""
        return await self._inner.forget(session_id)
