"""The look-up of saved things with only the readers a test gives it."""

from lamplighter.core import Deleted, Reader, Thing, Things
from lamplighter.ports import THING_KINDS, Failure, ThingKind, ThingName


async def _nothing(name: ThingName) -> Thing | Deleted | None | Failure:
    raise AssertionError(f"the test looks up no {name.kind}")


def things_with(readers: dict[ThingKind, Reader]) -> Things:
    """Give the look-up with these readers. Any other kind's fails the test."""
    return Things({kind: readers.get(kind, _nothing) for kind in THING_KINDS})
