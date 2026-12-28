"""The text the model reads from a connector tool's result."""

from collections.abc import Collection, Mapping
from typing import Any, cast

from lamplighter.ports import json_in_order

NO_TEXT = "[No text.]"
SHOWN_BELOW = "[An image, shown below.]"
# The most bytes of text one call gives, the same as a built-in tool's. The
# store's smallest blob is sized to hold that much once saved, in
# `app/config.py`, and the port's own cap is larger.
MOST_TEXT_BYTES = 8_388_608


def result_text(result: Mapping[str, Any], shown: Collection[int] = ()) -> str:
    """Give the text of a result whose shape `call_answer` has checked.

    Each text block gives its text, and so does each embedded file that
    holds text, which is how GitHub gives a file. Each other block gives one
    line that names its type and size. They are in the result's order, with
    a blank line between. A result with no text block shows its `structuredContent`
    first, as JSON in the server's order, so a server that answers only in structure is
    still read. `shown` holds the places of the blocks whose image the model
    is shown after the text. An empty result gives `[No text.]`. A text longer than
    `MOST_TEXT_BYTES` is cut, at a whole character, with a line that says so.
    """
    blocks = cast(list[dict[str, Any]], result.get("content", []))
    parts = [
        SHOWN_BELOW if place in shown else _block_text(block)
        for place, block in enumerate(blocks)
    ]
    has_text = any(block["type"] == "text" for block in blocks)
    if not has_text and "structuredContent" in result:
        parts.insert(0, json_in_order(result["structuredContent"]))
    return _within_cap("\n\n".join(parts) or NO_TEXT)


def _within_cap(text: str) -> str:
    encoded = text.encode("utf-8")
    if len(encoded) <= MOST_TEXT_BYTES:
        return text
    note = (
        f"\n\n[The text was cut at {MOST_TEXT_BYTES:,} bytes. The server sent"
        f" {len(encoded):,}.]"
    )
    kept = encoded[: MOST_TEXT_BYTES - len(note.encode("utf-8"))]
    # Only the last character can be cut part way, and it is left out.
    return kept.decode("utf-8", errors="ignore") + note


def _block_text(block: Mapping[str, Any]) -> str:
    if block["type"] == "text":
        return cast(str, block["text"])
    embedded = _embedded(block, "text")
    if embedded is not None:
        return embedded
    # An image or a file's bytes mean nothing to the model as text, and
    # base64 of them would only fill its context.
    return f"[{block['type']} block, {_size(block)} bytes, not shown]"


def _embedded(block: Mapping[str, Any], key: str) -> str | None:
    # An embedded resource holds its `text` or `blob` one level down.
    resource = block.get("resource")
    if block["type"] != "resource" or not isinstance(resource, dict):
        return None
    held = cast(dict[str, object], resource).get(key)
    return held if isinstance(held, str) else None


def _size(block: Mapping[str, Any]) -> int:
    # An image or audio block holds `data`. A link to a resource holds none.
    held: object = block.get("data", _embedded(block, "blob"))
    return len(held.encode("utf-8")) if isinstance(held, str) else 0
