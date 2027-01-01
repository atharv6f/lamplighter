"""Finds what a tool gave last in a session, whole, from the session's log."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import cast

from lamplighter.core.answered_calls import AnsweredCall, answered_calls
from lamplighter.core.event_types import TOOL_INTENT
from lamplighter.ports import (
    BlobHandle,
    BlobStore,
    Event,
    EventLog,
    Failure,
    JsonObject,
    from_stored,
)


@dataclass(frozen=True, slots=True)
class LastAnswer:
    """A tool's answer as it gave it, the call's arguments, and when it answered.

    `reads` says that the call could change nothing.
    """

    text: str
    arguments: JsonObject
    at: str
    reads: bool


async def last_answer(
    log: EventLog, blobs: BlobStore, session_id: str, tool: str
) -> LastAnswer | None | Failure:
    """Give what the tool gave last in the session, or None when it gave nothing.

    A call that failed gave nothing. An answer that was cut for the model is
    read whole from where it was saved.
    """
    events = await log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    found: AnsweredCall | None = None
    for call in answered_calls(events):
        if call.name == tool and not call.is_error:
            found = call
    if found is None:
        return None
    result = next(event for event in events if event.seq == found.seq)
    text = await _whole(blobs, result, found.text)
    if isinstance(text, Failure):
        return text
    return LastAnswer(text, found.arguments, result.at, _reads(events, result))


async def _whole(blobs: BlobStore, result: Event, text: str) -> str | Failure:
    saved = result.payload.get("full_output")
    if isinstance(saved, dict):
        whole = await blobs.get(from_stored(BlobHandle, saved))
        return whole if isinstance(whole, Failure) else whole.decode("utf-8")
    if result.payload.get("outside") is not True:
        return text
    # A note of the harness may follow the object that outside text comes in.
    wrapped, _ = json.JSONDecoder().raw_decode(text)
    return str(cast(JsonObject, wrapped)["outside_text"])


def _reads(events: Sequence[Event], result: Event) -> bool:
    return any(
        event.type == TOOL_INTENT
        and event.event_id == result.cause
        and event.payload.get("action_class") == "read"
        for event in events
    )
