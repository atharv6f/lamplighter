"""The promises of the rollout ledger, checked on every adapter of it."""

import asyncio
import dataclasses
from collections.abc import Callable, Coroutine, Sequence
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import FileRolloutLedger
from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.ports import (
    Approval,
    Failure,
    RolloutLedger,
    RolloutRow,
    refused_rollout_row,
)
from tests.contract.owner_part import parts_for
from tests.rollout_kit import (
    FIRST,
    LATER,
    OTHER_REVISION,
    SECOND,
    THIRD,
    by_rule,
    candidate,
    gate_passed,
    gate_side,
    in_share,
    notice,
    override,
    promoted,
    proposal_refused,
    report,
    reverted,
    shadow,
    share,
    source,
    tag,
    whole_rollout,
    withdrawn,
)

LEDGERS: dict[str, Callable[[Path], RolloutLedger]] = parts_for(
    "RolloutLedger",
    {
        "in_memory": lambda _: InMemoryRolloutLedger(),
        "file": lambda folder: FileRolloutLedger(folder / "loop" / "rollout.jsonl"),
    },
)


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


@pytest.fixture(params=list(LEDGERS.values()), ids=list(LEDGERS))
def ledger(request: pytest.FixtureRequest, tmp_path: Path) -> RolloutLedger:
    return request.param(tmp_path)


def rows(ledger: RolloutLedger) -> Sequence[RolloutRow]:
    found = run(ledger.rows())
    assert not isinstance(found, Failure), found
    return found


def added(ledger: RolloutLedger, *new: RolloutRow) -> None:
    for row in new:
        answer = run(ledger.append(row))
        assert answer is None, answer


def test_a_new_ledger_has_no_rows(ledger: RolloutLedger) -> None:
    assert list(rows(ledger)) == []


def test_rows_come_back_in_the_order_they_were_added(ledger: RolloutLedger) -> None:
    every = [*whole_rollout(), tag(), source(), proposal_refused()]
    added(ledger, *every)
    assert list(rows(ledger)) == every


def _started() -> list[RolloutRow]:
    return [override(FIRST, None), candidate(SECOND, FIRST)]


def _waiting() -> list[RolloutRow]:
    share_report = report(SECOND, "share", wait=True)
    return [*in_share(), share_report]


def _wait_promotion(rows: list[RolloutRow]) -> RolloutRow:
    return promoted(SECOND, rows[-1].row_id, Approval(kind="wait", rule=None), at=LATER)


def _gate_with(**fields: object) -> RolloutRow:
    row = gate_passed(SECOND, FIRST)
    return dataclasses.replace(row, body=dataclasses.replace(row.body, **fields))


# One row for each rule of the ledger, after the rows it needs, and the
# kind of failure it gets. Each is refused by its rule alone.
_REFUSALS: dict[
    str,
    tuple[
        Callable[[], list[RolloutRow]], Callable[[list[RolloutRow]], RolloutRow], str
    ],
] = {
    "shape": (list, lambda _: tag(None, None), "invalid_input"),
    "row id": (
        lambda: [tag()],
        lambda rows: dataclasses.replace(tag(), row_id=rows[0].row_id),
        "conflict",
    ),
    "candidate twice": (_started, lambda _: candidate(SECOND, FIRST), "conflict"),
    "stale parent": (
        lambda: [override(FIRST, None)],
        lambda _: candidate(SECOND, THIRD),
        "conflict",
    ),
    "outside on a tool": (
        lambda: [override(FIRST, None)],
        lambda _: candidate(SECOND, FIRST, "tool_description", "shell", True),
        "invalid_input",
    ),
    "claimed approval": (
        list,
        lambda _: override(FIRST, None, by="service"),
        "invalid_input",
    ),
    "override of no change": (
        lambda: [override(FIRST, None)],
        lambda _: override(FIRST, FIRST),
        "invalid_input",
    ),
    "move of no candidate": (
        lambda: [override(FIRST, None)],
        lambda _: gate_passed(SECOND, FIRST),
        "invalid_input",
    ),
    "gate in rollout": (
        lambda: [*in_share(), candidate(THIRD, FIRST)],
        lambda _: gate_passed(THIRD, FIRST),
        "conflict",
    ),
    "gate twice": (
        lambda: [*_started(), gate_passed(SECOND, FIRST), withdrawn(SECOND)],
        lambda _: gate_passed(SECOND, FIRST),
        "conflict",
    ),
    "gate on no keep": (
        _started,
        lambda _: _gate_with(dev=gate_side("dev", "reject", (FIRST, SECOND))),
        "invalid_input",
    ),
    "gate on an old baseline": (
        _started,
        lambda _: _gate_with(held_out=gate_side("held_out", "keep", (THIRD, SECOND))),
        "conflict",
    ),
    "gate at another revision": (
        _started,
        lambda _: dataclasses.replace(
            gate_passed(SECOND, FIRST), code_revision=OTHER_REVISION
        ),
        "conflict",
    ),
    "step not in rollout": (_started, lambda _: shadow(SECOND), "conflict"),
    "step at another revision": (
        lambda: [*_started(), gate_passed(SECOND, FIRST)],
        lambda _: shadow(SECOND, OTHER_REVISION),
        "conflict",
    ),
    "step out of order": (
        lambda: [*_started(), gate_passed(SECOND, FIRST)],
        lambda _: share(SECOND, "row-none"),
        "invalid_input",
    ),
    "promotion by a rule": (
        _waiting,
        lambda rows: promoted(SECOND, rows[-1].row_id, by_rule("share_report")),
        "invalid_input",
    ),
    "wait with no notice": (_waiting, _wait_promotion, "invalid_input"),
    "revert to no config": (
        whole_rollout,
        lambda _: reverted(THIRD, SECOND),
        "invalid_input",
    ),
    "second report": (
        lambda: in_share()[:5],
        lambda _: report(SECOND, "shadow"),
        "conflict",
    ),
    "notice of no wait": (
        lambda: [*in_share(), report(SECOND, "share")],
        lambda rows: notice(SECOND, rows[-1].row_id),
        "conflict",
    ),
}


@pytest.mark.parametrize("rule", list(_REFUSALS))
def test_a_row_a_rule_refuses_is_not_added_and_the_answer_says_why(
    ledger: RolloutLedger, rule: str
) -> None:
    before, bad, kind = _REFUSALS[rule]
    earlier = before()
    added(ledger, *earlier)
    row = bad(earlier)
    answer = run(ledger.append(row))
    assert answer == refused_rollout_row(earlier, row)
    assert isinstance(answer, Failure)
    assert (answer.kind, answer.effect) == (kind, "none")
    assert list(rows(ledger)) == earlier
