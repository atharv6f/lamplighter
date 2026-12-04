"""The memory index one session receives, saved once as its `memory_snapshot`. Pure."""

import hashlib

from lamplighter.core.memory_index import IndexText, memory_index
from lamplighter.core.memory_settings import MemorySettings
from lamplighter.ports import Failure, JsonObject, StoredItems


def snapshot_payload(
    stored: StoredItems | Failure,
    settings: MemorySettings,
    private: bool,
    bytes_per_token: int,
) -> JsonObject:
    """Give the payload of a session's `memory_snapshot`.

    When the items could not be read, the index is empty and `failed` names
    the failure's kind, so the session goes on with no index and the daily
    report can count it. `hash` is the SHA-256 of the text: with the config
    id and the code revision it is the run's whole identity, since the
    config id does not cover what memory holds.
    """
    if isinstance(stored, Failure):
        index = IndexText(text="", listed=(), more=0)
    else:
        index = memory_index(
            stored.items, settings.max_index_tokens, private, bytes_per_token
        )
    payload: JsonObject = {
        "text": index.text,
        "listed": list(index.listed),
        "more": index.more,
        "hash": hashlib.sha256(index.text.encode("utf-8")).hexdigest(),
        "private": private,
        "budget_tokens": settings.max_index_tokens,
    }
    if isinstance(stored, Failure):
        payload["failed"] = stored.kind
    return payload
