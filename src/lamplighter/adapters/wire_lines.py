"""Reads whole lines out of the bytes of a streamed HTTP body, one JSON value each."""

import codecs

from lamplighter.adapters.sse import SseEvent


class LineReader:
    """Takes the body in whatever pieces the network gives and hands back whole lines.

    Each line is given as an event with that line as its data, as
    `SseReader` gives the events of the other kind of stream.
    """

    def __init__(self) -> None:
        """Start with nothing read."""
        # A byte that is not UTF-8 becomes the replacement character, as in
        # `SseReader`, so the reader goes on.
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._unread = ""

    def feed(self, piece: bytes) -> list[SseEvent]:
        """Take the next bytes of the body and give every line they complete."""
        # Only "\n" ends a line. JSON text may hold the other characters
        # that `splitlines` would cut at.
        *lines, self._unread = (self._unread + self._decoder.decode(piece)).split("\n")
        return [SseEvent(name="message", data=line) for line in lines if line.strip()]
