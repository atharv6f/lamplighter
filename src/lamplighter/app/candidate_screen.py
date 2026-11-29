"""What `loop show` and `loop promote` print of a candidate before anything is done.

Its change in full, why it was made, the cases it was made from, how the
gate decided, the guard, what its rollout's reports counted, and how far
it got.
"""

from collections.abc import Sequence

from lamplighter.app.config_files import config_files, files_diff
from lamplighter.app.loop_parts import LoopParts
from lamplighter.app.loop_try import SHOWN
from lamplighter.bench import GateDecision
from lamplighter.ports import (
    CandidateRow,
    DecisionRow,
    Failure,
    GatePassedMove,
    GateSide,
    LedgerRow,
    MoveRow,
    OverrideRow,
    ReportRow,
    RolloutRow,
    TagRow,
    WithdrawnMove,
    canonical_json,
    from_plain,
)

FROM_OUTSIDE = "Made from runs that read outside text. Read every line."
# Enough lines of context to show every changed file whole: no file of a
# skill or a tool description comes near it.
_WHOLE_FILE = 1_000_000


async def candidate_screen(
    parts: LoopParts, rows: Sequence[RolloutRow], found: CandidateRow
) -> str | Failure:
    """Give the candidate's screen as lines of text, each ending in a newline.

    The decisions are read from the bench's ledger, and the reports are
    those after the candidate's latest pass of the gate. A failure is of
    a store.
    """
    body = found.body
    parent = await parts.configs.get(body.parent)
    if isinstance(parent, Failure):
        return parent
    changed = await parts.configs.get(body.candidate)
    if isinstance(changed, Failure):
        return changed
    ledger = await parts.bench.ledger.rows()
    if isinstance(ledger, Failure):
        return ledger
    lines = [
        f"Candidate {body.candidate[:SHOWN]}, a change to the {body.surface}"
        f" {body.target}, made by {_proposer(found)} from config"
        f" {body.parent[:SHOWN]}.",
        f"Reason: {body.reason}",
        _cases(rows, body.cases),
    ]
    if body.from_outside:
        lines.append(FROM_OUTSIDE)
    diff = files_diff(
        body.parent[:SHOWN],
        config_files(parent),
        body.candidate[:SHOWN],
        config_files(changed),
        _WHOLE_FILE,
    )
    text = "\n".join(lines) + "\n" + diff
    return text + "".join(f"{line}\n" for line in _measured(rows, ledger, found))


def _proposer(found: CandidateRow) -> str:
    proposer = found.body.proposer
    if proposer.kind == "you":
        return "you"
    if proposer.kind == "agent":
        return "the agent"
    return f"the model {proposer.model}"


def _cases(rows: Sequence[RolloutRow], cases: Sequence[str]) -> str:
    if not cases:
        return "Cases: none."
    named = [f"{case} ({_case_type(rows, case)})" for case in cases]
    return f"Cases: {', '.join(named)}."


def _case_type(rows: Sequence[RolloutRow], case: str) -> str:
    # A later tag takes the place of an earlier one.
    tags = [r for r in rows if isinstance(r, TagRow) and r.body.case == case]
    return tags[-1].body.failure_type if tags else "untagged"


def _measured(
    rows: Sequence[RolloutRow], ledger: Sequence[LedgerRow], found: CandidateRow
) -> list[str]:
    # The gate, the guard and the reports, from the latest pass of the
    # gate on, and the candidate's last step.
    candidate = found.body.candidate
    steps = [
        (index, row)
        for index, row in enumerate(rows)
        if isinstance(row, MoveRow | OverrideRow) and row.body.candidate == candidate
    ]
    passes = [
        (index, row)
        for index, row in steps
        if isinstance(row, MoveRow) and isinstance(row.body, GatePassedMove)
    ]
    if not passes:
        lines = ["It has not passed the gate."]
    else:
        start, gate = passes[-1]
        lines = _gate(gate, ledger)
        lines.extend(
            _report(row)
            for row in rows[start:]
            if isinstance(row, ReportRow) and row.body.candidate == candidate
        )
    if steps:
        lines.append(f"Its last step: {how_far(rows, candidate)}.")
    return lines


def how_far(rows: Sequence[RolloutRow], candidate: str) -> str:
    """Say the candidate's last step and when, or that it is only stored."""
    steps = [
        row
        for row in rows
        if isinstance(row, MoveRow | OverrideRow) and row.body.candidate == candidate
    ]
    if not steps:
        return "stored"
    return f"{_step(steps[-1])}, at {steps[-1].at}"


def _gate(gate: MoveRow, ledger: Sequence[LedgerRow]) -> list[str]:
    body = gate.body
    assert isinstance(body, GatePassedMove)
    return [
        _decision("Dev set", body.dev, ledger),
        _decision("Held-out set", body.held_out, ledger),
        f"Guard: down by {body.dev.guard_down} on the dev set and"
        f" {body.held_out.guard_down} on the held-out set. It stops at"
        f" {body.guard_margin}.",
    ]


def _decision(name: str, side: GateSide, ledger: Sequence[LedgerRow]) -> str:
    row = next(
        (r for r in ledger if isinstance(r, DecisionRow) and r.row_id == side.row_id),
        None,
    )
    if row is None:
        return f"{name}: {side.outcome}. Its decision row is not in the bench's ledger."
    decided = from_plain(GateDecision, row.body.decision)
    return (
        f"{name}: {side.outcome}, {decided.tasks_up} tasks up,"
        f" {decided.tasks_down} down, {decided.tasks_same} the same, in"
        f" {side.experiment}."
    )


def _report(row: ReportRow) -> str:
    body = row.body
    verdict = (
        "within limits" if body.within_limits else f"not within limits, {body.why}"
    )
    return f"The {body.stage} report: {verdict}. {canonical_json(body.numbers)}"


def _step(row: MoveRow | OverrideRow) -> str:
    if isinstance(row, OverrideRow):
        return "put in use by your override"
    body = row.body
    if isinstance(body, WithdrawnMove):
        return f"withdrawn, {body.why}"
    if body.stage == "promoted":
        return f"promoted by {body.approved_by.kind}"
    return body.stage
