"""A Word reader that knows only the made-up Word files of the tests."""

import json
from collections.abc import Sequence

from lamplighter.ports import (
    MOST_WORD_BYTES,
    Failure,
    FailureKind,
    JsonObject,
    NotText,
    PartDraft,
    ReadWordFile,
)

# What a made-up Word file starts with, so a chat takes it for one.
_START = b"PK\x03\x04"
_SOURCE = "fake_word_reader"


def fake_word_file(*lines: str, left_out: Sequence[NotText] = ()) -> bytes:
    """Give the bytes of a Word file with these lines.

    A line that starts with # is a heading.
    """
    return _START + json.dumps([lines, left_out]).encode()


class FakeWordReader:
    """Reads what `fake_word_file` wrote. Satisfies WordReader."""

    async def read(self, data: bytes) -> ReadWordFile | Failure:
        """Give each line as a part."""
        if len(data) > MOST_WORD_BYTES:
            return _failure("too_large", "This file is over 50 MB.")
        try:
            lines, left_out = json.loads(data.removeprefix(_START))
        except ValueError:
            return _failure("invalid_input", "This Word file is damaged.")
        no_ids = (None,) * len(lines)
        return ReadWordFile(tuple(map(_part, lines)), no_ids, tuple(left_out))


def _part(line: str) -> PartDraft:
    text = line.removeprefix("# ")
    body: JsonObject = {"runs": [{"text": text}]}
    if text == line:
        return PartDraft("paragraph", body, text)
    return PartDraft("heading", body, text, settings={"level": 1})


def _failure(kind: FailureKind, message: str) -> Failure:
    return Failure(kind, "none", message, _SOURCE)
