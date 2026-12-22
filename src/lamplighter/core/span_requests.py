"""Puts what each model was sent into its span, built again from the log.

A span is made from its run's events alone. A request holds the whole
session before it and the text it was shown under, so it is put in here,
just before the span is sent.
"""

import asyncio
import dataclasses
from collections.abc import Sequence

from lamplighter.core.log_as_seen import log_as_seen
from lamplighter.core.rebuilt_request import NotRebuilt, rebuilt_request
from lamplighter.core.run_spans import WholeSpan
from lamplighter.ports import (
    BlobStore,
    Event,
    EventLog,
    Failure,
    ModelContent,
    Span,
)

GONE = "The chat was deleted before its trace was sent."


async def with_requests(
    log: EventLog, blobs: BlobStore, whole: Sequence[WholeSpan]
) -> list[Span] | Failure:
    """Give the spans, each model call's with its request or why it has none.

    Each session is read once. Fails only when the log cannot be read.
    """
    sessions: dict[str, tuple[Event, ...]] = {}
    spans: list[Span] = []
    for made in whole:
        asked, content = made.asked, made.span.content
        # A request that names no text it was built under cannot be built
        # again, and its span already says so.
        if (
            asked is None
            or not isinstance(content, ModelContent)
            or asked.payload.get("built_under") is None
        ):
            spans.append(made.span)
            continue
        if asked.session_id not in sessions:
            read = await log_as_seen(log, asked.session_id)
            if isinstance(read, Failure):
                return read
            sessions[asked.session_id] = read
        filled = await _filled(blobs, sessions[asked.session_id], asked, content)
        spans.append(dataclasses.replace(made.span, content=filled))
        # A build takes a while in a long session and never waits, so the
        # service beside it is given its turn here.
        await asyncio.sleep(0)
    return spans


async def _filled(
    blobs: BlobStore, seen: Sequence[Event], asked: Event, content: ModelContent
) -> ModelContent:
    # A re-run's events are seen at other places than they were saved at.
    # The position in the whole log is the one thing that stays the same.
    as_seen = next((event for event in seen if event.pos == asked.pos), None)
    if as_seen is None:
        # The session was deleted since its events were read.
        return dataclasses.replace(content, not_shown=GONE)
    sent = await rebuilt_request(blobs, seen, as_seen)
    if isinstance(sent, NotRebuilt):
        return dataclasses.replace(content, not_shown=sent.why)
    return dataclasses.replace(
        content,
        system=sent.front.system,
        messages=sent.messages,
        tools=sent.front.tools,
        not_shown=None,
    )
