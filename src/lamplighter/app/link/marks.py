"""Each collection's mark, as it is now, from the function its capability registered."""

import dataclasses
from collections.abc import Iterable
from pathlib import Path

from lamplighter.app.config_record import Draft, draft_now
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
    "artifacts",
    "comments",
)


async def marks_of(
    context: LinkContext, names: Iterable[CollectionName]
) -> dict[str, Rev] | Failure:
    """Give the mark of each collection in `names` that has a mark function.

    A collection whose capability registered none is left out. The marks
    share one reading of your draft, so a status reads its files once,
    not once for each of the settings, the skills and the models.
    """
    context = dataclasses.replace(context, draft=_DraftOnce().read)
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


class _DraftOnce:
    # Reads the draft of each settings file the first time a mark asks for
    # it, and gives that reading to every mark after. The marks run one at
    # a time, so two never read the same file at once. A change to the
    # files during the pass shows at the next pass: the service works out
    # every mark again at each tick.

    def __init__(self) -> None:
        self._read: dict[Path, Draft | str] = {}

    async def read(self, settings: Path) -> Draft | str:
        if settings not in self._read:
            self._read[settings] = await draft_now(settings)
        return self._read[settings]
