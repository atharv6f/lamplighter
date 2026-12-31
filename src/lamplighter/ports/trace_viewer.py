"""The port for asking the trace viewer what it can show."""

from typing import Protocol

from lamplighter.ports.failure import Failure


class TraceViewer(Protocol):
    """The program that shows traces, asked about one span.

    Callers can rely on this:

    - Each call answers within two seconds, and changes nothing.
    - True means the viewer has a page for the span, and for its trace, now.
      False means it holds no such span: it was never sent, or it was
      deleted there.
    - `chat_page` gives the path, from the viewer's own address, of the page
      that shows the whole chat the span is in, now. It starts with `/` and
      holds only letters, digits and `/`, `-`, `_` and `=`. None means the
      viewer holds no such span.
    - A Failure means the viewer could not say. Its kind is `fatal` for a
      viewer off this Mac, which is never asked, and for an answer that
      cannot be read. It is `unavailable` when nothing listens at the
      viewer's address, so it is not running. It is `timeout` when the two
      seconds ran out, and `transient` for every other.
    - An expected failure is never raised.
    """

    async def holds(self, span_id: str) -> bool | Failure:
        """Say whether the viewer holds the span."""
        ...

    async def chat_page(self, span_id: str) -> str | None | Failure:
        """Give the path of the page of the chat that holds the span."""
        ...
