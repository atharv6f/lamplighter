"""`experiments`: the bench's book of experiments, as the app reads it."""

import dataclasses
from collections.abc import Sequence
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryEventLog, InMemoryLedger
from lamplighter.app.link import LinkContext, OwnParts
from lamplighter.app.link.experiments import (
    BAD_CURSOR,
    BAD_LIMIT,
    MARKS,
    NO_EXPERIMENT,
    ROWS_BYTES,
    experiment_get,
    experiment_list,
)
from lamplighter.app.link.wire_bench import BenchBook
from lamplighter.ports import (
    DecisionBody,
    DecisionRow,
    Failure,
    LedgerRow,
    RunSetBody,
    RunSetRow,
    saved_json,
    to_plain,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal
from tests.ledger_kit import RULE_HASH, loose, plan, run_set, start
from tests.link.test_notices import context_of
from tests.link.test_session_reads import run

AT = "2026-12-01T10:00:00.000Z"


def _decided(experiment: str, **decided: JsonValue) -> DecisionRow:
    body = DecisionBody(
        decision={"rule_hash": RULE_HASH, **decided},
        held_out_uses=0,
        same_config=False,
    )
    return DecisionRow(
        kind="decision",
        row_id=f"{experiment}-decided",
        at=AT,
        experiment=experiment,
        config_ids=("b" * 64, "c" * 64),
        code_revision="unknown",
        body=body,
    )


def _spent(row: RunSetRow, micro_dollars: int, unpriced: int = 0) -> RunSetRow:
    totals = {"micro_dollars": micro_dollars, "unpriced_trials": unpriced}
    body: RunSetBody = dataclasses.replace(row.body, totals=totals)
    return dataclasses.replace(row, body=body)


def _whole(
    experiment: str, spent: tuple[int, int], unpriced: int = 0
) -> list[LedgerRow]:
    return [
        dataclasses.replace(plan(experiment), at=AT),
        start(experiment, "baseline"),
        _spent(run_set(experiment, "baseline"), spent[0]),
        start(experiment, "candidate"),
        _spent(run_set(experiment, "candidate"), spent[1], unpriced),
    ]


CHANGED: JsonValue = [
    {
        "task": "task-a",
        "baseline_passes": 1,
        "baseline_valid": 3,
        "candidate_passes": 3,
        "candidate_valid": 3,
    }
]


def _book() -> list[LedgerRow]:
    # The first is decided; the second ran with a trial that had no price;
    # a loose run set belongs to neither; the third is only planned.
    return [
        *_whole("first", (1_000, 2_500)),
        _decided(
            "first",
            outcome="keep",
            why="better",
            tasks_up=1,
            tasks_down=0,
            tasks_same=1,
            changed=CHANGED,
        ),
        *_whole("second", (10, 20), unpriced=1),
        loose(),
        dataclasses.replace(plan("third", "held_out"), at=AT),
    ]


def _context(
    tmp_path: Path, rows: Sequence[LedgerRow] | None = None, made: bool = True
) -> tuple[LinkContext, InMemoryLedger]:
    ledger = InMemoryLedger()
    for row in _book() if rows is None else rows:
        assert run(ledger.append(row)) is None, row
    folder = tmp_path / "bench"
    if made:
        folder.mkdir(exist_ok=True)
    context = context_of(InMemoryEventLog({}, 200_000))
    own = OwnParts([BenchBook(ledger, folder)])
    return dataclasses.replace(context, own=own), ledger


def _listed(
    context: LinkContext, cursor: str | None = None, limit: int | None = None
) -> records.ExperimentListReturns:
    params = records.ExperimentListParams(cursor=cursor, limit=limit)
    found = run(experiment_list(context, params))
    assert isinstance(found, records.ExperimentListReturns), found
    return found


def _got(
    context: LinkContext, experiment: str
) -> records.ExperimentGetReturns | Refusal | Failure:
    params = records.ExperimentGetParams(experiment=experiment)
    return run(experiment_get(context, params))


def test_experiments_are_listed_newest_first_with_their_decision(
    tmp_path: Path,
) -> None:
    context, _ = _context(tmp_path)
    found = _listed(context)
    assert [e.id for e in found.experiments] == ["third", "second", "first"]
    third, second, first = found.experiments
    assert (first.outcome, first.why) == ("keep", "better")
    assert (first.up, first.down, first.same) == (1, 0, 1)
    assert first.cost == 3_500 and first.set == "dev"
    assert first.planned_at == AT
    assert (
        first.what.text == "bench/configs/made-up.toml against bench/configs/other.toml"
    )
    assert first.what.source == "harness"
    # A trial with no price leaves the whole cost unknown, never too low.
    assert second.cost is None and second.outcome is None
    # Only planned: nothing decided and nothing spent.
    assert third.set == "held_out" and third.cost is None and third.up is None
    assert found.next is None


def test_a_page_ends_where_the_next_begins(tmp_path: Path) -> None:
    context, _ = _context(tmp_path)
    first = _listed(context, limit=2)
    assert [e.id for e in first.experiments] == ["third", "second"]
    assert first.next == "second"
    rest = _listed(context, cursor=first.next, limit=2)
    assert [e.id for e in rest.experiments] == ["first"]
    assert rest.next is None


def test_a_cursor_not_given_or_a_limit_under_one_is_refused(tmp_path: Path) -> None:
    context, _ = _context(tmp_path)
    for params, text in (
        (records.ExperimentListParams(cursor="made-up", limit=None), BAD_CURSOR),
        (records.ExperimentListParams(cursor=None, limit=0), BAD_LIMIT),
    ):
        refused = run(experiment_list(context, params))
        assert isinstance(refused, Refusal), refused
        assert (refused.reason, refused.message.text) == ("bad_request", text)


def test_one_experiment_has_its_own_rows_and_each_changed_task(tmp_path: Path) -> None:
    context, ledger = _context(tmp_path)
    found = _got(context, "first")
    assert isinstance(found, records.ExperimentGetReturns), found
    saved = run(ledger.rows())
    assert not isinstance(saved, Failure)
    book = [row for row in saved if row.experiment == "first"]
    assert list(found.rows) == [to_plain(row) for row in book]
    assert found.changed_tasks == (
        records.ChangedTask(
            task="task-a", before="1 of 3 passed", after="3 of 3 passed"
        ),
    )
    second = _got(context, "second")
    assert isinstance(second, records.ExperimentGetReturns)
    assert second.changed_tasks == () and len(second.rows) == 5
    refused = _got(context, "made-up")
    assert isinstance(refused, Refusal)
    assert (refused.reason, refused.message.text) == ("no_such", NO_EXPERIMENT)


def test_a_row_too_large_for_the_answer_is_named_and_not_shown(tmp_path: Path) -> None:
    rows = _whole("big", (1, 2))
    large = rows[2]
    assert isinstance(large, RunSetRow)
    padded = {**large.body.run_set, "trials": ["x" * 1_000] * (ROWS_BYTES // 900)}
    rows[2] = dataclasses.replace(
        large, body=dataclasses.replace(large.body, run_set=padded)
    )
    context, _ = _context(tmp_path, rows)
    found = _got(context, "big")
    assert isinstance(found, records.ExperimentGetReturns), found
    shown = found.rows[2]
    assert isinstance(shown, dict) and shown["kind"] == "run_set"
    assert str(shown["not_shown"]).startswith("This row is ")
    assert found.rows[3] == to_plain(rows[3])
    assert sum(len(saved_json(row)) for row in found.rows) <= ROWS_BYTES


def test_before_the_bench_is_set_up_there_is_no_experiment(tmp_path: Path) -> None:
    context, _ = _context(tmp_path, made=False)
    assert _listed(context).experiments == ()
    refused = _got(context, "first")
    assert isinstance(refused, Refusal) and refused.reason == "no_such"


def _rev(context: LinkContext) -> str | Failure:
    async def marked() -> str | Failure:
        return await MARKS["experiments"](context)

    return run(marked())


def _mark(context: LinkContext) -> str:
    found = _rev(context)
    assert isinstance(found, str), found
    return found


def test_the_mark_moves_with_each_new_row_and_only_then(tmp_path: Path) -> None:
    context, ledger = _context(tmp_path, rows=[])
    empty = _mark(context)
    assert _mark(context) == empty
    assert run(ledger.append(dataclasses.replace(plan("later"), at=AT))) is None
    planned = _mark(context)
    assert planned != empty and _mark(context) == planned
    assert run(ledger.append(start("later", "baseline"))) is None
    assert _mark(context) not in (empty, planned)


class _Unread(InMemoryLedger):
    """A book that cannot be read."""

    async def rows(self) -> Sequence[LedgerRow] | Failure:
        return Failure(
            kind="unavailable", effect="none", message="Made-up.", source="test"
        )


def test_a_book_that_cannot_be_read_gives_its_failure(tmp_path: Path) -> None:
    context, _ = _context(tmp_path, rows=[])
    folder = tmp_path / "bench"
    context = dataclasses.replace(context, own=OwnParts([BenchBook(_Unread(), folder)]))
    assert isinstance(
        run(experiment_list(context, records.ExperimentListParams())), Failure
    )
    assert isinstance(_got(context, "first"), Failure)
    assert isinstance(_rev(context), Failure)
