"""The comparison measurement's judges: the rows it reads and how it rules."""

import json
from pathlib import Path

import pytest

from lamplighter.ports import JsonObject
from scripts.measure.model_compare_run import (
    IN_USE,
    Ended,
    bakeoff_rows,
    judged_comparison,
    judged_rows,
    tried_name,
)

TABLE = """
[[models]]
name = "made-up-small"
adapter = "openai_chat"
"""
NEWEST: JsonObject = {"model": "made-up-small", "against": IN_USE, "verdict": "worse"}
DONE = Ended("done", None)
CANCELLED = Ended("cancelled", None)


def _row(stage: str, weights: str = "a" * 64, rule: str = "r" * 64) -> JsonObject:
    body: JsonObject = {"stage": stage, "rule_hash": rule, "weights_sha256": weights}
    return {"kind": "bakeoff", "body": body}


def test_the_tried_name_is_the_one_table_s() -> None:
    assert tried_name(TABLE) == "made-up-small"
    with pytest.raises(SystemExit):
        tried_name(TABLE + TABLE)


def test_only_the_bake_off_s_rows_are_read(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.jsonl"
    assert bakeoff_rows(ledger) == []
    lines = [_row("candidate"), {"kind": "planted"}, _row("comparison")]
    ledger.write_text("".join(json.dumps(line) + "\n" for line in lines))
    assert [row["body"] for row in bakeoff_rows(ledger)] == [
        lines[0]["body"],
        lines[2]["body"],
    ]


def test_one_comparison_row_and_no_row_twice_holds() -> None:
    assert judged_rows([_row("candidate"), _row("comparison")])[1]
    assert not judged_rows([_row("candidate")])[1]
    assert not judged_rows([_row("candidate"), _row("candidate"), _row("comparison")])[
        1
    ]
    # The same stage of other weights is another model's row.
    other = _row("candidate", weights="b" * 64)
    assert judged_rows([_row("candidate"), other, _row("comparison")])[1]


def test_a_comparison_holds_when_the_last_ends_done_for_the_pair() -> None:
    assert judged_comparison([DONE], NEWEST, "made-up-small", cancelled=False)[1]
    assert judged_comparison(
        [CANCELLED, DONE], NEWEST, "made-up-small", cancelled=True
    )[1]


@pytest.mark.parametrize(
    ("ends", "newest", "cancelled"),
    [
        ([Ended("failed", {"kind": "unavailable"})], NEWEST, False),
        ([DONE], None, False),
        ([DONE], {**NEWEST, "model": "other"}, False),
        ([DONE], {**NEWEST, "against": "other"}, False),
        ([DONE], {**NEWEST, "verdict": "unsure"}, False),
        ([DONE], NEWEST, True),
        ([DONE, DONE], NEWEST, True),
    ],
)
def test_a_comparison_that_breaks_the_rule_fails(
    ends: list[Ended], newest: JsonObject | None, cancelled: bool
) -> None:
    assert not judged_comparison(ends, newest, "made-up-small", cancelled)[1]
