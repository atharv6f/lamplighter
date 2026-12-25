"""`record.blob`: a piece of a saved body, as text when the whole body is text."""

import base64

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.core.link import marked
from lamplighter.ports import BlobHandle, Failure, is_hash
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import TEXT_CHARS, Refusal, refusal

# The most bytes one piece of text holds. It is then never longer than
# a text sent whole, and stays well inside one line of the link even when
# every byte is a control character, each with its own unseen mark.
MOST_PIECE_BYTES = TEXT_CHARS

# The most bytes of any other body in one piece. As base64 it is 800,000
# characters, inside one line of the link, and an image of a few megabytes
# takes a handful of pieces.
MOST_BINARY_PIECE_BYTES = 600_000

# The store keeps bytes only, so the type a handle names is never read.
_ANY_TYPE = "application/octet-stream"

_NOT_KEPT = "No saved body has that id."
_NEGATIVE_SIZE = "blob.bytes: must be 0 or more."
_OFFSET_OUTSIDE = "offset: must be from 0 to the body's size."
_LIMIT_TOO_SMALL = "limit: must be 1 or more."
_INSIDE_A_CHARACTER = "offset: falls inside one character of the text."


async def record_blob(
    context: LinkContext, params: records.RecordBlobParams
) -> records.RecordBlobReturns | Refusal | Failure:
    """Give the bytes from `offset`, at most `limit` of them and never more than
    `MOST_PIECE_BYTES` of a text and `MOST_BINARY_PIECE_BYTES` of any other body.

    A body that is UTF-8 throughout comes as text, and each piece ends on a
    whole character, so a client joins the pieces as it reads them. Its
    source is `outside`: a body is named by its hash alone, so who wrote it
    is not known here, and the least trusted source is the one shown. Any
    other body comes as base64, and so does a text when `as_base64` asks for
    it.
    """
    # An id that is no hash names no body the store could hold.
    if not is_hash(params.blob.id):
        return refusal("no_such", _NOT_KEPT)
    refused = _bad_params(params)
    if refused is not None:
        return refused
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    blobs = context.own.get(RunRecordParts).blobs
    handle = BlobHandle(params.blob.id, params.blob.bytes, _ANY_TYPE)
    held = await blobs.exists(handle)
    if isinstance(held, Failure):
        return held
    if not held:
        return refusal("no_such", _NOT_KEPT)
    data = await blobs.get(handle)
    if isinstance(data, Failure):
        return data
    if params.offset > len(data):
        return refusal("bad_request", _OFFSET_OUTSIDE)
    if params.as_base64 or not _is_text(data):
        most = MOST_BINARY_PIECE_BYTES
        want = min(params.limit or most, most)
        return _bytes_piece(data, params.offset, want, head)
    if _inside_a_character(data, params.offset):
        return refusal("bad_request", _INSIDE_A_CHARACTER)
    want = min(params.limit or MOST_PIECE_BYTES, MOST_PIECE_BYTES)
    return _text_piece(data, params.offset, want, head)


def _bad_params(params: records.RecordBlobParams) -> Refusal | None:
    if params.blob.bytes < 0:
        return refusal("bad_request", _NEGATIVE_SIZE)
    if params.offset < 0:
        return refusal("bad_request", _OFFSET_OUTSIDE)
    if params.limit is not None and params.limit < 1:
        return refusal("bad_request", _LIMIT_TOO_SMALL)
    return None


def _is_text(data: bytes) -> bool:
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _inside_a_character(data: bytes, place: int) -> bool:
    # A UTF-8 continuation byte is 10xxxxxx: no character starts there.
    return place < len(data) and data[place] & 0xC0 == 0x80


def _bytes_piece(
    data: bytes, offset: int, want: int, head: int
) -> records.RecordBlobReturns:
    end = min(offset + want, len(data))
    return records.RecordBlobReturns(
        base64=base64.b64encode(data[offset:end]).decode("ascii"),
        next_offset=end if end < len(data) else None,
        at_pos=head,
    )


def _text_piece(
    data: bytes, offset: int, want: int, head: int
) -> records.RecordBlobReturns:
    end = _character_end(data, offset, min(offset + want, len(data)))
    text = data[offset:end].decode("utf-8")
    return records.RecordBlobReturns(
        text=marked(text, "outside"),
        next_offset=end if end < len(data) else None,
        at_pos=head,
    )


def _character_end(data: bytes, offset: int, end: int) -> int:
    # Back off to the start of the character the cut falls in. When the
    # piece would then be empty, as a limit smaller than one character
    # makes it, take that one whole character, so a reader always moves on.
    cut = end
    while _inside_a_character(data, cut):
        cut -= 1
    if cut > offset:
        return cut
    cut = end
    while _inside_a_character(data, cut):
        cut += 1
    return cut
