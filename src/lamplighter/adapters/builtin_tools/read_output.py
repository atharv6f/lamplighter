"""The read_output tool: one page of a saved text, read from the blob store."""

import re

from lamplighter.ports import (
    BlobHandle,
    BlobStore,
    Failure,
    JsonObject,
    ToolResult,
    ToolSpec,
    read_output_id,
)

MOST_PAGE_CHARS = 25_000
# About a page of a PDF, which most often holds what was looked for.
FOUND_PAGE_CHARS = 3_000
# What stands before the words found often says what they are about.
_BEFORE_FOUND_CHARS = 500
LEAST_ID_CHARS = 67
MOST_ID_CHARS = 74
# The type the cut saves its text under. The store keeps bytes only, so a
# handle's type plays no part in finding them.
_SAVED_TEXT = "text/plain; charset=utf-8"

SPEC = ToolSpec(
    name="read_output",
    description=(
        "Read more of a tool result, or of a file the user added, that was cut. Gives"
        " characters from offset on, and a first line that says where to go on."
    ),
    arguments_schema={
        "type": "object",
        "properties": {
            "id": {
                "type": "string",
                "minLength": LEAST_ID_CHARS,
                "maxLength": MOST_ID_CHARS,
                "description": 'The text after "saved as" in its note.',
            },
            "offset": {"type": "integer", "minimum": 0},
            "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": MOST_PAGE_CHARS,
                "description": (
                    f"How many characters. {MOST_PAGE_CHARS} when left out, or"
                    f" {FOUND_PAGE_CHARS} with find."
                ),
            },
            "find": {
                "type": "string",
                "minLength": 1,
                "maxLength": 200,
                "description": (
                    "Start just before the first place from offset on where these words"
                    " stand together."
                ),
            },
        },
        "required": ["id"],
        "additionalProperties": False,
    },
)


async def read_output(blobs: BlobStore, arguments: JsonObject) -> ToolResult:
    """Give the page the arguments ask for, or an error result."""
    text, offset, find = (
        arguments.get("id"),
        arguments.get("offset", 0),
        arguments.get("find"),
    )
    limit = arguments.get(
        "limit", MOST_PAGE_CHARS if find is None else FOUND_PAGE_CHARS
    )
    if not (
        type(offset) is int
        and type(limit) is int
        and offset >= 0
        and 1 <= limit <= MOST_PAGE_CHARS
    ):
        return _error(
            "read_output needs an id, an offset from 0 and a limit from 1"
            f" to {MOST_PAGE_CHARS}."
        )
    named = read_output_id(text) if isinstance(text, str) else None
    if not isinstance(text, str) or named is None:
        return _error(
            'That is not an output id. An id is the text after "saved as" in a'
            " result that was cut."
        )
    saved = await _saved_text(blobs, text, BlobHandle(*named, _SAVED_TEXT))
    if isinstance(saved, ToolResult):
        return saved
    if offset >= len(saved):
        return _error(
            f"The output has {len(saved)} characters. offset={offset} is past the end."
        )
    if find is None:
        return _page(saved, offset, limit, "")
    found = _place_of(str(find), saved, offset)
    if found is None:
        return _error(
            f"The words to find don't stand together from offset={offset} on. Try"
            " fewer or other words."
        )
    # A small limit still reaches the words.
    start = max(offset, found - min(_BEFORE_FOUND_CHARS, limit // 2))
    return _page(saved, start, limit, f"The words found start at {found}. ")


def _place_of(find: str, saved: str, offset: int) -> int | None:
    """Give where the words first stand from the offset on.

    A PDF breaks its lines anywhere, so any space may stand between two words.
    """
    words = r"\s+".join(re.escape(word) for word in find.split())
    match = re.compile(words, re.IGNORECASE).search(saved, offset) if words else None
    return match.start() if match else None


def _page(saved: str, start: int, limit: int, found: str) -> ToolResult:
    end = min(start + limit, len(saved))
    after = (
        "That is the end." if end == len(saved) else f"Use offset={end} to continue."
    )
    return ToolResult(
        f"[Characters {start} to {end} of {len(saved)}. {found}{after}]\n"
        + saved[start:end],
        False,
        "none",
    )


async def _saved_text(
    blobs: BlobStore, text: str, handle: BlobHandle
) -> str | ToolResult:
    # A store's message names the blob by its whole hash. In the session that
    # bare hash would stop an export, so only the failure's kind is given.
    held = await blobs.exists(handle)
    if isinstance(held, Failure):
        return _unreadable(text, held)
    if not held:
        return _error("There is no saved output with that id.")
    data = await blobs.get(handle)
    if isinstance(data, Failure):
        return _unreadable(text, data)
    # The cut saves UTF-8, but any blob whose hash is known can be named.
    return data.decode("utf-8", errors="replace")


def _unreadable(text: str, failure: Failure) -> ToolResult:
    return _error(
        f"The saved output {text} could not be read ({failure.kind}). Copy the id"
        " again from the note of the result that was cut."
    )


def _error(text: str) -> ToolResult:
    return ToolResult(text, True, "none")
