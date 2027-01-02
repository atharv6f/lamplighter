"""The links between saved things, and the port that reads them."""

from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.thing_name import ThingName

# How one thing is linked to another, read from the first to the second. A
# chat is `in` a folder. A message of a chat `used` what it links, and is
# `about` what was open where you typed it. An artifact is `made_in` a chat, and
# `made_from` what its text was taken from. A job was `set_up_in` a chat,
# `works_by` a skill, works `with` an account and `keeps` one artifact up to date.
type HowLinked = Literal[
    "in",
    "used",
    "about",
    "made_in",
    "made_from",
    "set_up_in",
    "works_by",
    "with",
    "keeps",
]


@dataclass(frozen=True, slots=True)
class ThingLink:
    """One thing is linked to another, `how`, since `at`, in the saved time form."""

    source: ThingName
    how: HowLinked
    target: ThingName
    at: str


@dataclass(frozen=True, slots=True)
class LinksSet:
    """Every link of one kind that `source` has from now on.

    They take the place of the ones it had. With no target it has none.
    """

    source: ThingName
    how: HowLinked
    targets: tuple[ThingName, ...]
    at: str


class LinkStore(Protocol):
    """Reads the links. Each is written in the same save as the thing it is on.

    Callers can rely on this:
    - A link is there as soon as the event or the row that makes it is, and
      never without it.
    - `linked_to` gives the links that lead to a thing, oldest first. A link
      that leads to a part of the thing, or to a version of it, leads to it
      too.
    - `linked_from` gives the links that lead away from the whole thing, oldest
      first.
    - A deleted chat and an emptied artifact have no links. A link to a
      deleted thing stays, for the thing's own reader to say that it was
      deleted.
    - No link says who may know of it. Before a run is told of one, each of
      its names passes the gate, and one that doesn't is left out before
      anything is counted.
    - An expected failure is returned, never raised.
    """

    async def linked_to(self, thing: ThingName) -> tuple[ThingLink, ...] | Failure:
        """Give every link that leads to the thing."""
        ...

    async def linked_from(self, thing: ThingName) -> tuple[ThingLink, ...] | Failure:
        """Give every link that leads from the thing."""
        ...
