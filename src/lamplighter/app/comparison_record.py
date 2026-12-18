"""The record of one comparison of models, made from the rows of the bench's book.

A comparison row names the tried model and the model in use, both
measured under the same rule row, and the rule's verdict. Its figures
are read from the two models' candidate rows: for each, the latest one
written before the comparison, since a model measured again keeps only
its latest row.
"""

from collections.abc import Mapping, Sequence

from lamplighter.bench import HARD, CandidateMeasures, hard_passed
from lamplighter.ports import BakeoffBody, BakeoffRow, LedgerRow, from_plain
from lamplighter.ports.owner_records import ComparisonRow, ModelComparison

type _Named = tuple[str, str, str]


def comparisons_in(rows: Sequence[LedgerRow]) -> tuple[ModelComparison, ...]:
    """Give every comparison in the book's rows, newest first."""
    found = [
        _comparison(rows[:place], row.at, row.body)
        for place, row in enumerate(rows)
        if isinstance(row, BakeoffRow) and row.body.stage == "comparison"
    ]
    return tuple(reversed(found))


def comparison_of(rows: Sequence[LedgerRow], row_id: str) -> ModelComparison:
    """Give the comparison of the row with this id, which must be a comparison."""
    for place, row in enumerate(rows):
        if row.row_id == row_id and isinstance(row, BakeoffRow):
            return _comparison(rows[:place], row.at, row.body)
    raise ValueError(f"no comparison row has the id {row_id}")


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
