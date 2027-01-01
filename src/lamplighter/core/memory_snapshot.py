"""The memory index a session's runs receive, saved as its `memory_snapshot`. Pure.

A session has one index for its private runs and one for its others, each
saved at the first run that needs it, since a private one may list facts
that only a private chat may see.
"""

import hashlib
from collections.abc import Sequence

from lamplighter.core.event_types import MEMORY_SNAPSHOT
from lamplighter.core.memory_index import IndexText, memory_index
from lamplighter.core.memory_settings import MemorySettings
from lamplighter.core.prompt_front import SkillEntry
from lamplighter.core.skill_news import listed_skills
from lamplighter.ports import RUN_STARTED, Event, Failure, JsonObject, StoredItems


def snapshot_payload(
    stored: StoredItems | Failure,
    settings: MemorySettings,
    private: bool,
    bytes_per_token: int,
    skills: Sequence[SkillEntry],
) -> JsonObject:
    """Give the payload of a session's `memory_snapshot`.

    When the items could not be read, the index is empty and `failed` names
    the failure's kind, so the session goes on with no index and the daily
    report can count it. `hash` is the SHA-256 of the text: with the config
    id and the code revision it is the run's whole identity, since the
    config id does not cover what memory holds. `skills` are those in the
    run's front, which the session keeps too.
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
        "skills": listed_skills(skills),
    }
    if isinstance(stored, Failure):
        payload["failed"] = stored.kind
    return payload


def saved_indexes(events: Sequence[Event]) -> frozenset[bool]:
    """Say which runs the session has an index for: True is private runs.

    Raises ValueError for a snapshot with no text, which is a broken log.
    """
    snapshots = [event for event in events if event.type == MEMORY_SNAPSHOT]
    if any(not isinstance(event.payload.get("text"), str) for event in snapshots):
        raise ValueError("a memory_snapshot has no text")
    return frozenset(_for_private(event) for event in snapshots)


def index_of_newest_run(events: Sequence[Event]) -> Event | None:
    """Give the `memory_snapshot` the session's newest run was given, if any."""
    newest = next((e for e in reversed(events) if e.type == RUN_STARTED), None)
    private = newest is not None and newest.payload.get("private") is True
    return next(
        (
            event
            for event in events
            if event.type == MEMORY_SNAPSHOT and _for_private(event) == private
        ),
        None,
    )


def _for_private(snapshot: Event) -> bool:
    return snapshot.payload.get("private") is True
