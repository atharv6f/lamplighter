"""Where a candidate stands, and since when, as the rollout's rows say.

A candidate is `suggested` from its own row until it passes the gate.
Its rollout's moves give `gate_passed`, `shadow` and `share`, and a
promotion, or an override that makes its config active, gives
`promoted`. It is `withdrawn` when a withdrawal names it, or when an
override or a going back ends its rollout, since both take it out of
use. It is `reverted` when a going back leaves it. A promoted candidate
that a later promotion replaces stays `promoted`: it left use by no step
of its own, and `improvement.get` names the config in use.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.ports import (
    CandidateRow,
    MoveRow,
    OverrideRow,
    RevertedMove,
    RolloutRow,
)
from lamplighter.ports.owner_records import CandidateStage

# The stages of a rollout, which an override or a going back ends.
_IN_ROLLOUT: frozenset[CandidateStage] = frozenset({"gate_passed", "shadow", "share"})


@dataclass(frozen=True, slots=True)
class StageNow:
    """A candidate's stage, and the time of the row that set it."""

    stage: CandidateStage
    since: str


@dataclass(frozen=True, slots=True)
class StageMove:
    """A row that moved the candidate, and the stage it moved it to."""

    row: RolloutRow
    stage: CandidateStage


def candidate_stage(rows: Sequence[RolloutRow], candidate: str) -> StageNow | None:
    """Give where `candidate` stands now, or None when no row makes it."""
    moves = stage_moves(rows, candidate)
    if not moves:
        return None
    return StageNow(moves[-1].stage, moves[-1].row.at)


def stage_moves(rows: Sequence[RolloutRow], candidate: str) -> list[StageMove]:
    """Give each row that set the candidate's stage, its own row first, in order."""
    moves: list[StageMove] = []
    for row in rows:
        if isinstance(row, CandidateRow) and row.body.candidate == candidate:
            moves.append(StageMove(row, "suggested"))
        elif moves:
            stage = _moved_to(row, candidate, moves[-1].stage)
            if stage is not None:
                moves.append(StageMove(row, stage))
    return moves


def _moved_to(
    row: RolloutRow, candidate: str, stage: CandidateStage
) -> CandidateStage | None:
    # The stage `row` moves the candidate to, or None when it moves it not.
    if isinstance(row, OverrideRow):
        if row.body.config == candidate:
            return "promoted"
        return "withdrawn" if stage in _IN_ROLLOUT else None
    if not isinstance(row, MoveRow):
        return None
    body = row.body
    if isinstance(body, RevertedMove):
        return _reverted_to(body, candidate, stage)
    if body.candidate != candidate:
        return None
    return body.stage


def _reverted_to(
    body: RevertedMove, candidate: str, stage: CandidateStage
) -> CandidateStage | None:
    if body.leaves == candidate:
        return "reverted"
    if body.to == candidate:
        return "promoted"
    return "withdrawn" if stage in _IN_ROLLOUT else None
