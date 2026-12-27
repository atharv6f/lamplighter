"""Reads whether a thing that isn't there was deleted."""

from lamplighter.core import Deleted
from lamplighter.ports import DeletedStore, Failure, ThingName


async def gone(store: DeletedStore, name: ThingName) -> Deleted | None | Failure:
    """Give that the thing was deleted, with its private mark, or None.

    A part or a version is the whole thing's, so the thing is looked up
    without them.
    """
    found = await store.get(ThingName(name.kind, name.id))
    if found is None or isinstance(found, Failure):
        return found
    return Deleted(name, found.private)
