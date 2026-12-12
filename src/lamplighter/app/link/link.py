"""The capability `link`: the status. `link.hello` is answered by the link service."""

from collections.abc import Mapping

from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.marks import every_mark
from lamplighter.ports import Failure
from lamplighter.ports.owner_records import StatusGetParams, StatusGetReturns


async def status_get(
    context: LinkContext, params: StatusGetParams
) -> StatusGetReturns | Failure:
    """Give the status now, every collection's mark, and the place read at."""
    # Taken before the status is read, so a client that applies every
    # change after it misses none that the status left out.
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    status = await context.status()
    if isinstance(status, Failure):
        return status
    revs = await every_mark(context)
    if isinstance(revs, Failure):
        return revs
    return StatusGetReturns(status=status, revs=revs, at_pos=at_pos)


READS: Mapping[str, ReadHandler] = {"status.get": status_get}
