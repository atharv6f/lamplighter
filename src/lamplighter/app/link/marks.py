"""Each collection's mark, as it is now, from the function its capability registered."""

from collections.abc import Iterable

from lamplighter.app.link.context import LinkContext
from lamplighter.ports import Failure
from lamplighter.ports.owner_records import CollectionName, Rev

# The collections whose marks a saved event can move: the feed works them
# out again after each batch, so their signals come with no lag.
MOVED_BY_EVENTS: tuple[CollectionName, ...] = (
    "attention",
    "job_runs",
    "copies",
    "operations",
)


async def marks_of(
    context: LinkContext, names: Iterable[CollectionName]
) -> dict[str, Rev] | Failure:
    """Give the mark of each collection in `names` that has a mark function.

    A collection whose capability registered none is left out.
    """
    found: dict[str, Rev] = {}
    for name in names:
        mark = context.marks.get(name)
        if mark is None:
            continue
        rev = await mark(context)
        if isinstance(rev, Failure):
            return rev
        found[name] = rev
    return found


async def every_mark(context: LinkContext) -> dict[str, Rev] | Failure:
    """Give the mark of every collection that has a mark function."""
    return await marks_of(context, context.marks)
