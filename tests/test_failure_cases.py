"""How a failure case is named and marked, as pure functions."""

import dataclasses
import hashlib

from lamplighter.core import (
    Case,
    case_id,
    case_types,
    kept_from_proposer,
    ran_outside,
    source_cases,
    trial_run,
)
from lamplighter.ports import RolloutRow, SourceBody, SourceRow, TagBody, TagRow
from tests.test_transcript import event, result

AT = "2026-11-29T08:00:00.000Z"
CASE = Case(
    case="0123456789abcdef",
    source="bench",
    run="made-up/task/1",
    when="2026-11-29",
    config="a" * 12,
    kept_here=False,
    from_outside=False,
    held_out_source=False,
    failure_type=None,
)


def tag(row_id: str, case: str | None, failure_type: str) -> TagRow:
    body = TagBody(
        case=case,
        candidate=None if case is not None else "c" * 64,
        failure_type=failure_type,
    )
    return TagRow("tag", row_id, AT, "command", "5" * 40, body)


def source(row_id: str, task: str, *cases: str) -> SourceRow:
    return SourceRow("source", row_id, AT, "command", "5" * 40, SourceBody(task, cases))


def test_a_case_id_is_the_start_of_the_hash_of_where_it_came_from() -> None:
    run = trial_run("made-up--baseline", "made-up-task", 2)
    assert run == "made-up--baseline/made-up-task/2"
    whole = hashlib.sha256(f"case:bench:{run}".encode()).hexdigest()
    assert case_id("bench", run) == whole[:16]
    assert case_id("bench", run) != case_id("bench", run.replace("/2", "/3"))


def test_a_run_is_from_outside_when_a_result_or_a_message_is() -> None:
    plain = result(2, "c1", "port = 80")
    tainted = event(3, "tool_result", {"call_id": "c2", "text": "x", "tainted": True})
    wrapped = event(4, "tool_result", {"call_id": "c3", "text": "x", "outside": True})
    # Only a tool marks itself tainted; a message is marked outside.
    marked = event(5, "user_message", {"text": "x", "tainted": True})
    forwarded = event(6, "user_message", {"text": "x", "outside": True})
    assert not ran_outside([plain, marked])
    assert ran_outside([plain, tainted])
    assert ran_outside([wrapped])
    assert ran_outside([plain, forwarded])


def test_the_latest_tag_of_a_case_is_its_type() -> None:
    rows: list[RolloutRow] = [
        tag("r1", "1" * 16, "first-type"),
        tag("r2", "2" * 16, "other-type"),
        tag("r3", "1" * 16, "second-type"),
        tag("r4", None, "a-candidates-type"),
    ]
    assert case_types(rows) == {"1" * 16: "second-type", "2" * 16: "other-type"}


def test_only_the_named_tasks_sources_are_given() -> None:
    rows: list[RolloutRow] = [
        source("r1", "held-out-task", "1" * 16, "2" * 16),
        source("r2", "dev-task", "3" * 16),
        tag("r3", "4" * 16, "made-up-type"),
    ]
    assert source_cases(rows, {"held-out-task"}) == {"1" * 16, "2" * 16}
    assert source_cases(rows, ()) == frozenset()


def test_a_kept_case_and_a_held_out_source_are_kept_from_the_proposer() -> None:
    assert kept_from_proposer(CASE) is None
    assert (
        kept_from_proposer(dataclasses.replace(CASE, kept_here=True))
        == "kept on this Mac"
    )
    held_out = dataclasses.replace(CASE, held_out_source=True)
    assert kept_from_proposer(held_out) == "held-out source"
    # Outside text alone does not keep a case away: its packet leaves it out.
    assert kept_from_proposer(dataclasses.replace(CASE, from_outside=True)) is None
