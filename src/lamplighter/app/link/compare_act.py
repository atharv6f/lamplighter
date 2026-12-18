"""The act `model.compare`: start comparing a model on this Mac with the model in use.

The comparison is long work (`model_compare.py`). The act saves its row
as running and answers at once; the operation's result, once it ends, is
the comparison as `model.compared` gives it.

One comparison runs at a time, since two would run three servers. Asking
again for the model being compared gives back the work that runs, and
asking for another model while one runs is refused with `bad_request`.

Expected failures, and what each becomes:
- a name that is no model of yours: `no_such`;
- no model on this Mac in use: `no_local_model`;
- a model that cannot be compared, said in the message: `bad_request`;
- a service given nothing to compare with, or a config in use that does
  not build here: `local_model_down`, since no model can be started.
"""

from collections.abc import Mapping
from typing import cast

from lamplighter.app.compare_pair import Pair, pair_of
from lamplighter.app.config import read_place
from lamplighter.app.config_record import config_from_record
from lamplighter.app.draft_in_use import version_now
from lamplighter.app.link.act_runner import ActRow, Plan, Started, Unchanged
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.long_work import Progress
from lamplighter.app.model_compare import CompareParts, compare
from lamplighter.core.link import operation_of
from lamplighter.ports import Failure, OperationRow
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import ModelCompareParams, ModelCompareReturns

CALL = "model.compare"


async def model_compare(
    context: LinkContext, params: ModelCompareParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan starting the comparison of the model named, or give the one running."""
    del client
    parts = context.own.find(CompareParts)
    if parts is None:
        return refusal("local_model_down", "This service has no bench to compare on.")
    running = await _running(context)
    if isinstance(running, Failure):
        return running
    if running is not None:
        return _running_answer(running, params.model)
    pair = await _pair(context, parts, params.model)
    if not isinstance(pair, Pair):
        return pair
    found = pair

    async def work(progress: Progress) -> JsonValue | Refusal | Failure:
        return await compare(parts, found, progress)

    return Plan(Started(work), state=pair.tried.name)


async def _running(context: LinkContext) -> OperationRow | None | Failure:
    rows = await context.operations.store.all()
    if isinstance(rows, Failure):
        return rows
    # Rows a kill left running are failed at the next start, before the
    # link serves, so a row still running is work running here.
    return next(
        (row for row in rows if row.started_by == CALL and row.state == "running"),
        None,
    )


def _running_answer(running: OperationRow, model: str) -> Unchanged | Refusal:
    named = cast(str, running.params["model"])
    if named != model:
        return refusal(
            "bad_request",
            f"A comparison of {named} is running. Cancel it, or wait for its end.",
        )
    return Unchanged(ModelCompareReturns(operation=operation_of(running), at_pos=0))


async def _pair(
    context: LinkContext, parts: CompareParts, model: str
) -> Pair | Refusal | Failure:
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    if now.active is None:
        return refusal("no_local_model", "No config is in use yet.")
    try:
        config = config_from_record(now.active, read_place(stores.settings))
    except (OSError, ValueError) as error:
        return refusal(
            "local_model_down", f"The config in use does not build here: {error}"
        )
    rule = parts.measure.bakeoff.rule()
    if isinstance(rule, Failure):
        return refusal("bad_request", rule.message)
    return pair_of(config, model, rule, parts.home)


ACTS: Mapping[str, ActRow] = {CALL: ActRow(handler=model_compare)}
