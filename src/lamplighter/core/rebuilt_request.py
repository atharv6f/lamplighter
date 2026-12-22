"""Finds the text a saved model call was shown under, and builds its request again."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.sent_request import SentRequest, read_shown_under, sent_request
from lamplighter.ports import (
    BlobHandle,
    BlobStore,
    Event,
    Failure,
    from_plain,
    is_hash,
)

NOT_KEPT = (
    "What this step was shown under was not kept: it was saved before"
    " requests kept it, or keeping it failed. So it cannot be built again."
)
NOT_READ = "What this step was shown under could not be read: {why}"
NOT_BUILT = "This step cannot be built again: {why}"
NOT_THE_SAME = (
    "This step cannot be built again as it was sent: built now, it has"
    " another size, so the code that builds requests has changed since."
)


@dataclass(frozen=True, slots=True)
class NotRebuilt:
    """Why a model call's request cannot be built again, in words for a reader."""

    why: str


async def rebuilt_request(
    blobs: BlobStore, events: Sequence[Event], asked: Event
) -> SentRequest | NotRebuilt:
    """Give what the request `asked` sent, or say why it cannot be built again.

    `events` are its session's, as the run saw them. A blob that is missing
    or damaged is a fact about the store and not a fault of the caller, so
    it is said as one more reason.
    """
    handle = _shown_handle(events, asked)
    if handle is None:
        return NotRebuilt(NOT_KEPT)
    data = await blobs.get(handle)
    if isinstance(data, Failure):
        return NotRebuilt(NOT_READ.format(why=data.message))
    shown = read_shown_under(data)
    if shown is None:
        return NotRebuilt(NOT_READ.format(why="it is not the text saved."))
    before = [event for event in events if event.seq < asked.seq]
    sent = sent_request(before, asked, shown)
    if isinstance(sent, Failure):
        return NotRebuilt(NOT_BUILT.format(why=sent.message))
    return NotRebuilt(NOT_THE_SAME) if sent is None else sent


def _shown_handle(events: Sequence[Event], asked: Event) -> BlobHandle | None:
    # The first request of the session under a hash that saved its text
    # lists the blob's handle. When an earlier save failed, that is a
    # later request, so every event of the session is looked at: the blob
    # is named by the hash, so any listing of it holds the same text.
    under = asked.payload.get("built_under")
    if not isinstance(under, str) or not is_hash(under):
        return None
    for event in events:
        listed = event.payload.get("blobs")
        if not isinstance(listed, list):
            continue
        for item in listed:
            try:
                handle = from_plain(BlobHandle, item)
            except ValueError:
                continue
            if handle.sha256 == under:
                return handle
    return None
