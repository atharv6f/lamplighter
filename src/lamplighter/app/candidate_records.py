"""A candidate as the owner link gives it: its record, and the evidence behind it.

Everything is read from the rollout's rows, the bench's book of
experiments and the stored configs, which are only ever added to, and a
stored config never changes under its id. So a candidate's mark,
`candidate_rev`, is a hash of its record and its evidence: any new row
about it moves the mark. The one count read from elsewhere, the actions
a shadow report's rehearsals wanted, is left out of the hash: it is read
from the sessions the report names, which were whole when it was
written, so it only drops if one is deleted, and a list need not read
every log to give each mark.
"""

import dataclasses
import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from lamplighter.app.loop_try import candidate_type
from lamplighter.bench import GateDecision as BenchDecision
from lamplighter.core.link.candidate_stage import StageMove, stage_moves
from lamplighter.core.link.marked_text import marked
from lamplighter.ports import (
    CandidateRow,
    DecisionRow,
    LedgerRow,
    MoveRow,
    OverrideRow,
    PlanRow,
    ReportRow,
    RevertedMove,
    RolloutRow,
    RolloutState,
    WithdrawnMove,
    canonical_json,
    from_stored,
    to_plain,
)
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_records import (
    Candidate,
    GateDecision,
    MarkedText,
    Move,
    StageReport,
    TextSource,
    WhoApproved,
)


@dataclass(frozen=True, slots=True)
class Evidence:
    """What `candidate.get` shows besides the record: the gate, reports, moves."""

    gate: tuple[GateDecision, ...]
    reports: tuple[StageReport, ...]
    moves: tuple[Move, ...]


def candidate_record(
    rows: Sequence[RolloutRow],
    state: RolloutState,
    found: CandidateRow,
    evidence: Evidence,
) -> Candidate:
    """Give the candidate `found` as a record, its mark made from `evidence`."""
    body = found.body
    moves = stage_moves(rows, body.candidate)
    rollout = state.rollout
    in_rollout = rollout if rollout and rollout.candidate == body.candidate else None
    notice = None if in_rollout is None else in_rollout.notice
    record = Candidate(
        id=body.candidate,
        parent=body.parent,
        surface=body.surface,
        target=body.target,
        stage=moves[-1].stage,
        stage_since=moves[-1].row.at,
        proposed_by=body.proposer.kind,
        proposer_model=body.proposer.model,
        proposer_cost=(
            body.proposer.micro_dollars if body.proposer.kind == "model" else None
        ),
        reason=marked(body.reason, proposer_source(found)),
        read_outside=body.from_outside,
        # Read from the type it has now: one given a type since has a trial.
        not_measured=candidate_type(rows, found) is None,
        cases=body.cases,
        share_permille=None if in_rollout is None else in_rollout.share_permille,
        promote_after=None if notice is None else notice.body.promote_after,
        can_wait=not body.from_outside and body.surface != "tool_description",
        candidate_rev="",
    )
    rev = _hash([to_plain(record), to_plain(with_wanted(evidence, _none(evidence)))])
    return dataclasses.replace(record, candidate_rev=rev)


def candidate_evidence(
    rows: Sequence[RolloutRow], ledger: Sequence[LedgerRow], candidate: str
) -> Evidence:
    """Give the gate's decisions, the stage reports and the moves of `candidate`.

    The decisions are those of the book's dev and held-out experiments
    of the candidate against any config, oldest first. The reports are
    every one about it, oldest first, each with no wanted action counted
    yet: `with_wanted` adds the counts.
    """
    return Evidence(
        gate=gate_decisions(ledger, candidate),
        reports=tuple(
            _report(row)
            for row in rows
            if isinstance(row, ReportRow) and row.body.candidate == candidate
        ),
        moves=tuple(
            _move(each, candidate) for each in stage_moves(rows, candidate)[1:]
        ),
    )


def all_moves(rows: Sequence[RolloutRow]) -> tuple[Move, ...]:
    """Give every move of a candidate's stage and of the config in use, newest first.

    A row can move several candidates, as a going back that leaves one
    and ends another's rollout. An override or a going back that moves no
    candidate into or out of use, such as one to your own config, is a
    move of the config in use alone, with no candidate.
    """
    by_row: dict[str, list[Move]] = {}
    for found in rows:
        if isinstance(found, CandidateRow):
            candidate = found.body.candidate
            for each in stage_moves(rows, candidate)[1:]:
                by_row.setdefault(each.row.row_id, []).append(_move(each, candidate))
    moves: list[Move] = []
    for row in rows:
        found = by_row.get(row.row_id, [])
        if not any(move.stage in ("promoted", "reverted") for move in found):
            found = [*found, *_config_move(row)]
        moves.extend(found)
    return tuple(reversed(moves))


def with_wanted(evidence: Evidence, wanted: Sequence[int]) -> Evidence:
    """Give the evidence with each report's count of wanted actions, in order."""
    reports = tuple(
        dataclasses.replace(report, wanted=count)
        for report, count in zip(evidence.reports, wanted, strict=True)
    )
    return dataclasses.replace(evidence, reports=reports)


def _none(evidence: Evidence) -> list[int]:
    # No wanted action counted for any report: the counts stay out of the mark.
    return [0] * len(evidence.reports)


def gate_decisions(
    ledger: Sequence[LedgerRow], candidate: str
) -> tuple[GateDecision, ...]:
    """Give each decision of the gate on the candidate, oldest first.

    The guard's experiments compare copies routed to another model, whose
    ids are not the candidate's, so only the gate's own two sets are here.
    """
    splits = {
        row.experiment: row.body.split for row in ledger if isinstance(row, PlanRow)
    }
    return tuple(
        _decision(row, splits.get(row.experiment, "dev"))
        for row in ledger
        if isinstance(row, DecisionRow) and row.config_ids[-1:] == (candidate,)
    )


def proposer_source(found: CandidateRow) -> TextSource:
    """Say who wrote the candidate's words: you, or a model (the agent's too)."""
    return "you" if found.body.proposer.kind == "you" else "model"


def changed_texts(
    before: Mapping[str, str], after: Mapping[str, str], source: TextSource
) -> tuple[MarkedText | None, MarkedText]:
    """Give the text a candidate replaces, or None for a new file, and its own.

    `before` and `after` are the parent's and the candidate's files by
    path. A change of one file gives that file's text. A change of more
    than one, such as a skill with several files, gives each changed
    file under a line naming its path. The text replaced is your config
    in use as it was, so it is marked as yours.
    """
    paths = sorted(p for p in {*before, *after} if before.get(p) != after.get(p))
    old = {p: before[p] for p in paths if p in before}
    new = {p: after[p] for p in paths if p in after}
    return (
        marked(_joined(old, len(paths) > 1), "you") if old else None,
        marked(_joined(new, len(paths) > 1), source),
    )


def _joined(texts: Mapping[str, str], named: bool) -> str:
    if not named:
        return "".join(texts.values())
    return "".join(f"--- {path}\n{text}" for path, text in texts.items())


def _decision(row: DecisionRow, split: str) -> GateDecision:
    decided = from_stored(BenchDecision, row.body.decision)
    return GateDecision(
        experiment=row.experiment,
        set=split,
        outcome=decided.outcome,
        why=decided.why,
        # A gate that stopped before its test counted no task either way.
        up=decided.tasks_up or 0,
        down=decided.tasks_down or 0,
        same=decided.tasks_same or 0,
    )


def _report(row: ReportRow) -> StageReport:
    body = row.body
    return StageReport(
        stage=body.stage,
        at=row.at,
        within_limits=body.within_limits,
        why=body.why,
        runs=body.runs,
        numbers=body.numbers,
        wanted=0,
    )


def _move(each: StageMove, candidate: str) -> Move:
    row = each.row
    if isinstance(row, OverrideRow):
        approved = row.body.approved_by
        # An override of another config ended the rollout: your step.
        why = None if each.stage == "promoted" else "you"
        return Move(
            at=row.at,
            stage=each.stage,
            candidate=candidate,
            approved=WhoApproved(by=approved.kind, rule=approved.rule),
            why=why,
        )
    assert isinstance(row, MoveRow), row
    body = row.body
    why: str | None = body.why if isinstance(body, WithdrawnMove) else None
    to = body.to if isinstance(body, RevertedMove) else None
    if isinstance(body, RevertedMove) and each.stage == "withdrawn":
        why = "you"
    return Move(
        at=row.at,
        stage=each.stage,
        candidate=candidate,
        approved=WhoApproved(by=body.approved_by.kind, rule=body.approved_by.rule),
        why=why,
        to=to,
    )


def _config_move(row: RolloutRow) -> list[Move]:
    # The move of the config in use by a row that moved no candidate in or
    # out of use: an override to your own config, or a going back between
    # two that no candidate made.
    if isinstance(row, OverrideRow):
        approved = row.body.approved_by
        who = WhoApproved(by=approved.kind, rule=approved.rule)
        return [Move(at=row.at, stage="promoted", approved=who, to=row.body.config)]
    if isinstance(row, MoveRow) and isinstance(row.body, RevertedMove):
        body = row.body
        who = WhoApproved(by=body.approved_by.kind, rule=body.approved_by.rule)
        return [Move(at=row.at, stage="reverted", approved=who, to=body.to)]
    return []


def _hash(value: JsonValue) -> str:
    plain = canonical_json(value)
    return hashlib.sha256(plain.encode("utf-8")).hexdigest()
