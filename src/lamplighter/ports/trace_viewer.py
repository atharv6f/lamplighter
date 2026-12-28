"""The port for asking the trace viewer whether it can show a span."""

from typing import Protocol

from lamplighter.ports.failure import Failure


class TraceViewer(Protocol):
    """The program that shows traces, asked whether it holds a span.

    Callers can rely on this:

    - `holds` answers within two seconds, and changes nothing.
    - True means the viewer has a page for the span, and for its trace, now.
      False means it holds no such span: it was never sent, or it was
      deleted there.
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
