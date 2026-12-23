"""How a streamed body of one JSON value a line is cut into its lines."""

import pytest

from lamplighter.adapters.sse import SseEvent
from lamplighter.adapters.wire_lines import LineReader

BODY = '{"a": "café"}\n\r\n{"b": "one\u2028two"}\r\n'.encode()


def read(body: bytes, piece_size: int) -> list[SseEvent]:
    reader = LineReader()
    events: list[SseEvent] = []
    for start in range(0, len(body), piece_size):
        events += reader.feed(body[start : start + piece_size])
    return events


@pytest.mark.parametrize("piece_size", [1, 2, 3, 7, 16, 1000])
def test_lines_are_the_same_however_the_body_is_cut(piece_size: int) -> None:
    first, second = read(BODY, piece_size)
    assert first.data == '{"a": "café"}'
    # A line separator inside a text ends nothing.
    assert second.data.strip() == '{"b": "one\u2028two"}'


def test_a_line_is_given_only_when_its_end_arrives() -> None:
    reader = LineReader()
    assert reader.feed(b'{"a": 1}') == []
    assert [event.data for event in reader.feed(b"\n")] == ['{"a": 1}']
