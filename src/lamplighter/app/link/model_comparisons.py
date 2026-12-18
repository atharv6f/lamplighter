"""The read `model.compared`: each model tried against the one in use, from the bench.

The book is read whole, as the bake-off's own commands read it. Until
the bench's folder is made there is no book, and no comparison. A book
that cannot be read is a fault, as any store that cannot be read is.
"""

from collections.abc import Mapping

from lamplighter.app.comparison_record import comparisons_in
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.wire_bench import BenchBook
from lamplighter.ports import Failure
from lamplighter.ports.owner_records import ModelComparedParams, ModelComparedReturns


async def model_compared(
    context: LinkContext, params: ModelComparedParams
) -> ModelComparedReturns | Failure:
    """Give every comparison in the bench's book, newest first."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    book = context.own.get(BenchBook)
    if not book.folder.is_dir():
        return ModelComparedReturns(comparisons=(), at_pos=at_pos)
    rows = await book.ledger.rows()
    if isinstance(rows, Failure):
        return rows
    return ModelComparedReturns(comparisons=comparisons_in(rows), at_pos=at_pos)


READS: Mapping[str, ReadHandler] = {"model.compared": model_compared}
