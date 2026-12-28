"""A trace sink that adds every batch to a file before it answers, for a killed chat.

A kill can come at any moment, so the file is the record of what the sink
was given: one line of JSON per span, each batch written in one call that
reaches the operating system at once. A test reads the file back and
checks it against the spans of the log.
"""

import json
import os
from collections.abc import Sequence
from pathlib import Path

from lamplighter.ports import Failure, Span, TracePlace, from_plain, to_plain

SPANS_SENT = "spans_sent.jsonl"


class SpanFileSink:
    """Keeps every span it is given, copies too, in a file. It never fails."""

    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def leaves_this_mac(self) -> bool:
        return False

    async def export(self, spans: Sequence[Span], place: TracePlace) -> Failure | None:
        if not spans:
            return None
        lines = "".join(json.dumps(to_plain(span)) + "\n" for span in spans)
        held = os.open(self._path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            # A line of its own first, in case a kill tore the last one.
            os.write(held, b"\n" + lines.encode())
        finally:
            os.close(held)
        return None

    async def clear_other_places(
        self, trace_ids: Sequence[str], place: TracePlace
    ) -> Failure | None:
        return None

    async def forget(self, chat_id: str) -> Failure | None:
        raise AssertionError("a killed chat never deletes a session")


def spans_in(path: Path) -> list[Span]:
    """Give every span the file holds, copies too, in the order they came.

    A kill inside a write leaves the start of a line. The sink never
    answered for that batch, so the torn line is passed over.
    """
    if not path.exists():
        return []
    spans: list[Span] = []
    for line in path.read_text(errors="replace").splitlines():
        try:
            data = json.loads(line)
        except ValueError:
            continue
        spans.append(from_plain(Span, data))
    return spans
