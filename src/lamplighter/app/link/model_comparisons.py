"""The read `model.compared`: each model tried against the one in use, from the bench.

A comparison is a row of the bench's book that names the tried model and
the model in use, both measured under the same rule row, and the rule's
verdict. Its figures are read from the two models' candidate rows: for
each, the latest one written before the comparison, since a model
measured again keeps only its latest row.

The book is read whole, as the bake-off's own commands read it. Until
the bench's folder is made there is no book, and no comparison. A book
that cannot be read is a fault, as any store that cannot be read is.
"""

from collections.abc import Mapping, Sequence

from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.wire_bench import BenchBook
from lamplighter.bench import HARD, CandidateMeasures, hard_passed
from lamplighter.ports import BakeoffBody, BakeoffRow, Failure, LedgerRow, from_plain
from lamplighter.ports.owner_records import (
    ComparisonRow,
    ModelComparedParams,
    ModelComparedReturns,
    ModelComparison,
)

type _Named = tuple[str, str, str]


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
    comparisons = [
        _comparison(rows[:place], row.at, row.body)
        for place, row in enumerate(rows)
        if isinstance(row, BakeoffRow) and row.body.stage == "comparison"
    ]
    return ModelComparedReturns(comparisons=tuple(reversed(comparisons)), at_pos=at_pos)


def _comparison(
    before: Sequence[LedgerRow], at: str, body: BakeoffBody
) -> ModelComparison:
    against = body.criteria["against"]
    if not isinstance(against, Mapping):
        raise ValueError("the book let in a comparison with no model in use")
    in_use_named = (
        str(against["server"]),
        str(against["model"]),
        str(against["weights_sha256"]),
    )
    tried = _latest(before, (body.server, body.model, body.weights_sha256))
    in_use = _latest(before, in_use_named)
    return ModelComparison(
        model=body.model,
        against=in_use.model,
        ran_at=at,
        rows=_rows(_measures(tried), _measures(in_use)),
        requirements_met=hard_passed(tried),
        requirements=len(HARD),
        verdict=str(body.criteria["verdict"]),
    )


def _latest(before: Sequence[LedgerRow], named: _Named) -> BakeoffBody:
    # The book takes a row only under its latest rule row, and a comparison
    # only once both its models have a candidate row under it, so the
    # latest candidate row of a model before the comparison is one under
    # the comparison's own rule row.
    for row in reversed(before):
        if not isinstance(row, BakeoffRow) or row.body.stage != "candidate":
            continue
        body = row.body
        if (body.server, body.model, body.weights_sha256) == named:
            return body
    raise ValueError(f"the book let in a comparison of {named[1]} never measured")


def _measures(body: BakeoffBody) -> CandidateMeasures | None:
    # A row whose measures do not read, which the rule puts out at its
    # step 2, shows no figures.
    try:
        return from_plain(CandidateMeasures, body.criteria)
    except ValueError:
        return None


def _rows(
    tried: CandidateMeasures | None, in_use: CandidateMeasures | None
) -> tuple[ComparisonRow, ...]:
    return tuple(
        ComparisonRow(
            measure=measure,
            tried=None if tried is None else figure(tried),
            in_use=None if in_use is None else figure(in_use),
            unit=unit,
        )
        for measure, unit, figure in _FIGURES
    )


def _usable_percent(measures: CandidateMeasures) -> float:
    usable = measures.usable_replies
    return usable.usable * 100 / usable.total


def _first_word_seconds(measures: CandidateMeasures) -> float:
    return measures.first_token_ms.median_ms / 1000


def _tokens_per_second(measures: CandidateMeasures) -> float:
    # The speed the rule orders by: writing a reply after a prompt of
    # 32,000 tokens.
    return measures.tokens_per_second.generation_32k_milli / 1000


def _peak_memory_bytes(measures: CandidateMeasures) -> float:
    memory = measures.peak_memory
    return memory.footprint_bytes + memory.added_bytes


_FIGURES = (
    ("usable_replies", "percent", _usable_percent),
    ("first_word_seconds", "seconds", _first_word_seconds),
    ("tokens_per_second", "tokens_per_second", _tokens_per_second),
    ("peak_memory_bytes", "bytes", _peak_memory_bytes),
)

READS: Mapping[str, ReadHandler] = {"model.compared": model_compared}
