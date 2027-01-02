"""What you deleted and can still bring back, and the port that reads it."""

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.thing_name import ThingName

# How long a deleted thing can be brought back.
DELETED_KEPT = timedelta(days=30)


@dataclass(frozen=True, slots=True)
class DeletedThing:
    """One deleted thing.

    `kept_here` is the mark it had when it was deleted. `emptied_at` is None
    while the thing can be brought back. Once it is set, nothing is left of
    what the thing said: `title` is None, and `kept` holds at most `helpers`.

    `kept` is what bringing it back needs that its own saved rows don't
    hold: the chats a folder held, a skill's files, or the `chat` a check lives
    in. For a chat that went with helpers, the act store puts their session ids
    there as `helpers`.
    """

    name: ThingName
    title: str | None
    kept_here: bool
    at: str
    emptied_at: str | None = None
    kept: JsonObject = field(default_factory=dict[str, JsonValue])


class DeletedStore(Protocol):
    """Reads what was deleted. The act store writes it, each with its act.

    A fact isn't here: the memory store keeps the facts you forgot.

    Callers can rely on this:
    - `get` gives a deleted thing for good, also once it is emptied, so an
      id that was deleted is never taken for a new one. It gives None for
      a thing that was never deleted, and for one that was brought back.
    - `kept` gives every deleted thing that can be brought back, the newest
      first.
    - `blobs_of` gives the hash of every blob the kept rows of a deleted
      thing may name. It can give a hash that names no blob.
    - An expected failure is returned, never raised.
    """

    async def get(self, name: ThingName) -> DeletedThing | None | Failure:
        """Give the deleted thing with this name, or None."""
        ...

    async def kept(self) -> tuple[DeletedThing, ...] | Failure:
        """Give what can be brought back, the newest first."""
        ...

    async def blobs_of(self, name: ThingName) -> frozenset[str] | Failure:
        """Give the hashes in the kept rows of a deleted thing."""
        ...
