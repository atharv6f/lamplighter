"""The capability `operations`: long work's list, one piece of it, and its cancel."""

from collections.abc import Mapping

from lamplighter.app.link.act_runner import ActRow, Plan, Saved
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.core.link import operation_of, operations_listed, operations_mark
from lamplighter.ports import ActChange, Failure, OperationRow
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CollectionName,
    Operation,
    OperationCancelParams,
    OperationCancelReturns,
    OperationGetParams,
    OperationGetReturns,
    OperationListParams,
    OperationListReturns,
)

_NO_SUCH = "No long work has that id."


async def operation_list(
    context: LinkContext, params: OperationListParams
) -> OperationListReturns | Failure:
    """Give the work running now and the work that ended within a day, newest first."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    rows = await _listed(context)
    if isinstance(rows, Failure):
        return rows
    return OperationListReturns(
        operations=tuple(operation_of(row) for row in rows),
        rev=operations_mark(rows),
        at_pos=at_pos,
    )


async def operation_get(
    context: LinkContext, params: OperationGetParams
) -> OperationGetReturns | Refusal | Failure:
    """Give one piece of work, with its result once it has ended, however long ago."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    row = await context.operations.store.get(params.operation)
    if isinstance(row, Failure):
        return row
    if row is None:
        return refusal("no_such", _NO_SUCH)
    return OperationGetReturns(operation=operation_of(row), at_pos=at_pos)


async def operation_now(
    context: LinkContext, operation_id: str
) -> Operation | None | Failure:
    """Give one piece of work as it is now, or None once its row is gone."""
    row = await context.operations.store.get(operation_id)
    if row is None or isinstance(row, Failure):
        return row
    return operation_of(row)


async def operation_cancel(
    context: LinkContext, params: OperationCancelParams, client: str
) -> Plan | Refusal | Failure:
    """Save that you asked to cancel the work, while it runs.

    Work that has ended changes nothing, and the act is still remembered.
    The work's flag goes up after the save, so the row says the cancel
    was asked before the work can end on it.
    """
    del client
    row = await context.operations.store.get(params.operation)
    if isinstance(row, Failure):
        return row
    if row is None:
        return refusal("no_such", _NO_SUCH)
    asked = (row.operation_id,) if row.state == "running" else ()
    way = Saved(ActChange(cancel_asked=asked), OperationCancelReturns(at_pos=0))
    return Plan(way, state=row.state, session_id=row.session_id)


async def _flag_raised(
    context: LinkContext, params: OperationCancelParams, answer: JsonObject
) -> JsonObject:
    context.operations.cancel(params.operation)
    return answer


async def _listed(context: LinkContext) -> tuple[OperationRow, ...] | Failure:
    rows = await context.operations.store.all()
    if isinstance(rows, Failure):
        return rows
    return operations_listed(rows, context.clock.now())


async def _operations_rev(context: LinkContext) -> str | Failure:
    rows = await _listed(context)
    if isinstance(rows, Failure):
        return rows
    return operations_mark(rows)


READS: Mapping[str, ReadHandler] = {
    "operation.list": operation_list,
    "operation.get": operation_get,
}

ACTS: Mapping[str, ActRow] = {
    "operation.cancel": ActRow(handler=operation_cancel, after_save=_flag_raised),
}

MARKS: Mapping[CollectionName, MarkOf] = {"operations": _operations_rev}
