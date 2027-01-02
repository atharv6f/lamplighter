"""Looks up a saved thing by its name, through the one gate every such read passes."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from lamplighter.ports import (
    THING_KINDS,
    Asker,
    Failure,
    ThingKind,
    ThingName,
    may_know,
)

# All a run is told when a thing can't be read. The reader's own words may
# name a kept thing, or say that one is there.
UNREADABLE = Failure(
    kind="unavailable",
    effect="none",
    message="Saved things can't be looked up now.",
    source="things",
)


@dataclass(frozen=True, slots=True)
class Thing:
    """A saved thing as it is now, without its text.

    `kept_here` says that only you and a kept run may know of it.
    `outside` says that some of its words came from outside this Mac, so
    what is made from them is marked too. `version` moves with what the
    thing says: a chat's own events, a fact's status, a job's or a skill's
    text. A new title or a confirm may leave it. It is None for a kind that
    keeps none. For a name with a
    part, the marks are the whole thing's.
    """

    name: ThingName
    title: str
    kept_here: bool
    outside: bool
    version: str | None


@dataclass(frozen=True, slots=True)
class Deleted:
    """A thing that was there once.

    `kept_here` is true also when nothing left says whether it was kept here.
    """

    name: ThingName
    kept_here: bool


# Reads one kind. It gives None for a name that was never there, a part or a
# version that never was included. It isn't told who asks, so the gate alone
# decides what they get.
type Reader = Callable[[ThingName], Awaitable[Thing | Deleted | None | Failure]]


class Things:
    """The readers of every kind, behind the gate."""

    def __init__(self, readers: Mapping[ThingKind, Reader]) -> None:
        """Look things up through `readers`, which must have one for each kind."""
        missing = set(THING_KINDS) - readers.keys()
        if missing:
            raise ValueError(f"no reader for: {', '.join(sorted(missing))}")
        self._readers = readers

    async def look(
        self, name: ThingName, asker: Asker
    ) -> Thing | Deleted | None | Failure:
        """Give the thing, that it was deleted, or None when there is none.

        A kept thing gives None to a run that isn't private, as an id
        that was never there does.
        """
        found = await self._readers[name.kind](name)
        if isinstance(found, Failure):
            return found if asker == "you" else UNREADABLE
        if found is None or not may_know(asker, found.kept_here):
            return None
        return found
