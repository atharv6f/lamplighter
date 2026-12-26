"""`record.blob`: a saved body read in pieces, as text or as base64."""

import base64
import dataclasses

from lamplighter.adapters.in_memory import InMemoryBlobStore, InMemoryEventLog
from lamplighter.adapters.owner_rpc import line_of
from lamplighter.app.link import LinkContext, OwnParts
from lamplighter.app.link.record_blob import (
    MOST_BINARY_PIECE_BYTES,
    MOST_PIECE_BYTES,
    record_blob,
)
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.ports import BlobHandle, Failure
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import FRAME_BYTES, Refusal
from lamplighter.ports.owner_wire import to_wire
from tests.link.feeds import save_made
from tests.link.made_events import Log
from tests.link.run_record_kit import saved_record
from tests.link.test_notices import context_of
from tests.link.test_session_reads import run

_FOUR_BYTES = "\U0001f56f"  # A candle, four bytes in UTF-8.


def _held(*bodies: bytes) -> tuple[LinkContext, list[records.BlobRef]]:
    log = InMemoryEventLog({}, 200_000)
    run(save_made(log, Log().started()))
    blobs = InMemoryBlobStore(5_000_000)
    refs: list[records.BlobRef] = []
    for body in bodies:
        handle = run(blobs.put(body, "text/plain"))
        assert isinstance(handle, BlobHandle), handle
        refs.append(records.BlobRef(id=handle.sha256, bytes=handle.size))
    parts = RunRecordParts(
        effects=saved_record().ledger,
        blobs=blobs,
        undoer=None,
        summarized_by=frozenset(),
    )
    return dataclasses.replace(context_of(log), own=OwnParts([parts])), refs


def _asked(
    context: LinkContext, blob: records.BlobRef, offset: int, limit: int | None = None
) -> records.RecordBlobReturns | Refusal | Failure:
    params = records.RecordBlobParams(blob=blob, offset=offset, limit=limit)
    return run(record_blob(context, params))


def _piece(
    context: LinkContext, blob: records.BlobRef, offset: int, limit: int | None = None
) -> records.RecordBlobReturns:
    found = _asked(context, blob, offset, limit)
    assert isinstance(found, records.RecordBlobReturns), found
    return found


def _refused(found: object) -> str:
    assert isinstance(found, Refusal), found
    return found.reason


def _read_all(context: LinkContext, blob: records.BlobRef, limit: int) -> list[str]:
    # Each piece as a client reads it, from the start to the end.
    pieces: list[str] = []
    offset: int | None = 0
    while offset is not None:
        found = _piece(context, blob, offset, limit)
        assert found.text is not None and found.base64 is None
        pieces.append(found.text.text)
        offset = found.next_offset
    return pieces


def test_a_text_body_comes_in_pieces_that_join_back_whole() -> None:
    context, (blob,) = _held(b"line one\nline two\n")
    pieces = _read_all(context, blob, 7)
    assert pieces == ["line on", "e\nline ", "two\n"]
    first = _piece(context, blob, 0, 7)
    assert first.text is not None and first.text.source == "outside"
    assert first.at_pos == 1


def test_a_piece_never_cuts_a_character() -> None:
    text = f"ab{_FOUR_BYTES}cd{_FOUR_BYTES}"
    context, (blob,) = _held(text.encode())
    assert _read_all(context, blob, 4) == ["ab", _FOUR_BYTES, "cd", _FOUR_BYTES]


def test_a_limit_smaller_than_a_character_still_moves_on() -> None:
    context, (blob,) = _held(f"{_FOUR_BYTES}{_FOUR_BYTES}".encode())
    assert _read_all(context, blob, 1) == [_FOUR_BYTES, _FOUR_BYTES]


def test_an_offset_inside_a_character_is_refused() -> None:
    context, (blob,) = _held(f"a{_FOUR_BYTES}".encode())
    assert _refused(_asked(context, blob, 2)) == "bad_request"


def test_a_body_that_is_not_utf8_comes_as_base64() -> None:
    body = bytes(range(256))
    context, (blob,) = _held(body)
    first = _piece(context, blob, 0, 200)
    rest = _piece(context, blob, 200)
    assert first.text is None and first.base64 is not None
    assert (first.next_offset, rest.next_offset) == (200, None)
    assert rest.base64 is not None
    joined = base64.b64decode(first.base64) + base64.b64decode(rest.base64)
    assert joined == body


def test_a_text_asked_for_as_base64_comes_with_its_own_bytes() -> None:
    body = f"tea,tins\r\n{_FOUR_BYTES},\x00\x1b".encode() * 40_000
    context, (blob,) = _held(body)
    joined, offset, pieces = b"", 0, 0
    while offset is not None:
        params = records.RecordBlobParams(blob=blob, offset=offset, as_base64=True)
        found = run(record_blob(context, params))
        assert isinstance(found, records.RecordBlobReturns), found
        assert found.text is None and found.base64 is not None
        joined += base64.b64decode(found.base64)
        offset, pieces = found.next_offset, pieces + 1
    # It has a large body's pieces, not a text's, whatever character they cut.
    assert (joined, pieces) == (body, 2)


def test_a_piece_is_never_longer_than_the_most_a_piece_holds() -> None:
    body = b"x" * (MOST_PIECE_BYTES + 10)
    context, (blob,) = _held(body)
    found = _piece(context, blob, 0, MOST_PIECE_BYTES * 2)
    assert found.text is not None and len(found.text.text) == MOST_PIECE_BYTES
    assert found.next_offset == MOST_PIECE_BYTES
    assert _piece(context, blob, 0).next_offset == MOST_PIECE_BYTES


def test_an_image_comes_in_large_pieces_that_each_fit_in_one_line() -> None:
    body = b"\xff" * (MOST_BINARY_PIECE_BYTES + 10)
    context, (blob,) = _held(body)
    found = _piece(context, blob, 0)
    assert found.next_offset == MOST_BINARY_PIECE_BYTES
    reply: JsonObject = {"jsonrpc": "2.0", "id": 1, "result": to_wire(found)}
    assert len(line_of(reply)) < FRAME_BYTES
    assert _piece(context, blob, 0, len(body)).next_offset == MOST_BINARY_PIECE_BYTES


def test_an_image_of_four_megabytes_takes_a_handful_of_pieces() -> None:
    context, (blob,) = _held(b"\xff" * 4_000_000)
    pieces, offset = 0, 0
    while offset is not None:
        offset = _piece(context, blob, offset).next_offset
        pieces += 1
    assert pieces <= 8


def test_a_piece_of_control_characters_fits_in_one_line() -> None:
    # Every byte gets an escape and an unseen mark of its own.
    context, (blob,) = _held(b"\x01" * MOST_PIECE_BYTES)
    found = _piece(context, blob, 0)
    assert found.text is not None and len(found.text.unseen) == MOST_PIECE_BYTES
    reply: JsonObject = {"jsonrpc": "2.0", "id": 1, "result": to_wire(found)}
    assert len(line_of(reply)) < FRAME_BYTES


def test_the_offset_at_the_end_gives_an_empty_last_piece() -> None:
    context, (blob,) = _held(b"done")
    found = _piece(context, blob, 4)
    assert found.text is not None and found.text.text == ""
    assert found.next_offset is None


def test_an_offset_past_the_end_is_refused() -> None:
    context, (blob,) = _held(b"done")
    assert _refused(_asked(context, blob, 5)) == "bad_request"


def test_a_body_not_kept_is_no_such() -> None:
    context, _ = _held()
    missing = records.BlobRef(id="e" * 64, bytes=3)
    assert _refused(_asked(context, missing, 0)) == "no_such"


def test_bad_params_are_refused() -> None:
    context, (blob,) = _held(b"done")
    assert _refused(_asked(context, blob, -1)) == "bad_request"
    assert _refused(_asked(context, blob, 0, 0)) == "bad_request"
    negative = records.BlobRef(id=blob.id, bytes=-1)
    assert _refused(_asked(context, negative, 0)) == "bad_request"


def test_an_id_that_is_no_hash_names_no_body() -> None:
    context, _ = _held(b"done")
    not_a_hash = records.BlobRef(id="E" * 64, bytes=4)
    assert _refused(_asked(context, not_a_hash, 0)) == "no_such"
