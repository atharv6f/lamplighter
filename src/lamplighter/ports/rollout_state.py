"""What the rollout rows add up to: the active config, the rollout, what is unused.

It sits beside the port, as the ledger's rules do, because the rules need
it and a port never imports core.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal

from lamplighter.ports.rollout_ledger import (
    GatePassedMove,
    MoveRow,
    NoticeRow,
    OverrideRow,
    PromotedMove,
    ReportRow,
    RevertedMove,
    RolloutRow,
    ShadowMove,
    ShareMove,
    WithdrawnMove,
)

type Stage = Literal["gate_passed", "shadow", "share"]


@dataclass(frozen=True, slots=True)
class Rollout:
    """The one candidate in rollout, from its latest `gate_passed` row.

    `stage_since` is the time of the move that set its stage. The reports
    and the notice are this rollout's own: any from before its
    `gate_passed` row no longer count.
    """

    candidate: str
    stage: Stage
    gate_passed: MoveRow
    stage_since: str
    share_permille: int | None
    shadow_report: ReportRow | None
    share_report: ReportRow | None
    notice: NoticeRow | None


@dataclass(frozen=True, slots=True)
class RolloutState:
    """What the rows say now.

    `active` is the config runs use, None before the first override.
    `history` is every config that has been active, in the order each
    first was. `revert_to` is the config a plain revert makes active, or
    None. `out_of_use` holds every config a row took out of use and no
    later row brought back. `streak` counts the promotions since the last
    override, revert or withdrawal from a rollout.
    """

    active: str | None
    history: tuple[str, ...]
    revert_to: str | None
    rollout: Rollout | None
    out_of_use: frozenset[str]
    streak: int


@dataclass(frozen=True, slots=True)
class _Tally:
    # The state as the rows are read. `back` is the stack that reverts
    # walk down; its last entry is `revert_to`.
    active: str | None = None
    history: tuple[str, ...] = ()
    back: tuple[str, ...] = ()
    rollout: Rollout | None = None
    out_of_use: frozenset[str] = frozenset()
    streak: int = 0


def rollout_state(rows: Sequence[RolloutRow]) -> RolloutState:
    """Read the rows in order and give what they add up to."""
    tally = _Tally()
    for row in rows:
        tally = _after(tally, row)
    return RolloutState(
        active=tally.active,
        history=tally.history,
        revert_to=tally.back[-1] if tally.back else None,
        rollout=tally.rollout,
        out_of_use=tally.out_of_use,
        streak=tally.streak,
    )


def waits_for_a_trial(state: RolloutState, candidate: str | None) -> bool:
    """Say whether a stored candidate was never in rollout, used or put away."""
    in_rollout = state.rollout is not None and state.rollout.candidate == candidate
    return (
        not in_rollout
        and candidate not in state.history
        and candidate not in state.out_of_use
    )


def withdrawn_untried(rows: Sequence[RolloutRow], candidate: str | None) -> bool:
    """Say whether a candidate was withdrawn before it ever passed the gate.

    Its trial can still be running then. What it finds puts nothing in
    rollout, since you said no.
    """
    first = next(
        (r for r in rows if isinstance(r, MoveRow) and r.body.candidate == candidate),
        None,
    )
    return first is not None and isinstance(first.body, WithdrawnMove)


def last_made_active(rows: Sequence[RolloutRow]) -> OverrideRow | MoveRow | None:
    """Give the row that made the active config active, or None when none has.

    Every override, promotion and revert the ledger let in made its config
    active, so the last of them made the active one.
    """
    for row in reversed(rows):
        if isinstance(row, OverrideRow):
            return row
        if isinstance(row, MoveRow) and isinstance(
            row.body, PromotedMove | RevertedMove
        ):
            return row
    return None


def _after(tally: _Tally, row: RolloutRow) -> _Tally:
    if isinstance(row, OverrideRow):
        return _made_active(_cut_short(tally), row.body.config, streak=0)
    if isinstance(row, ReportRow):
        return _with_report(tally, row)
    if isinstance(row, NoticeRow):
        return _with_notice(tally, row)
    if isinstance(row, MoveRow):
        return _moved(tally, row)
    # Candidates, refused proposals, tags and sources move nothing.
    return tally


def _moved(tally: _Tally, row: MoveRow) -> _Tally:
    body = row.body
    if isinstance(body, GatePassedMove) and body.candidate is not None:
        return _gate_passed(tally, row, body.candidate)
    if isinstance(body, (ShadowMove, ShareMove)):
        return _staged(tally, row, body)
    if isinstance(body, PromotedMove) and body.candidate is not None:
        return _made_active(
            replace(tally, rollout=None), body.candidate, streak=tally.streak + 1
        )
    if isinstance(body, WithdrawnMove) and body.candidate is not None:
        if tally.rollout is None or tally.rollout.candidate != body.candidate:
            # One that waited for its trial: no rollout ends with it, and the
            # promotions counted so far still stand.
            return replace(tally, out_of_use=tally.out_of_use | {body.candidate})
        return replace(
            tally,
            rollout=None,
            out_of_use=tally.out_of_use | {body.candidate},
            streak=0,
        )
    if isinstance(body, RevertedMove):
        return _reverted(tally, body)
    return tally


def _gate_passed(tally: _Tally, row: MoveRow, candidate: str) -> _Tally:
    rollout = Rollout(
        candidate=candidate,
        stage="gate_passed",
        gate_passed=row,
        stage_since=row.at,
        share_permille=None,
        shadow_report=None,
        share_report=None,
        notice=None,
    )
    return replace(tally, rollout=rollout, out_of_use=tally.out_of_use - {candidate})


# The ledger's rules let in a stage, a report or a notice only for the
# candidate in rollout, so the three below read no other.


def _staged(tally: _Tally, row: MoveRow, body: ShadowMove | ShareMove) -> _Tally:
    if tally.rollout is None:
        return tally
    permille = body.share_permille if isinstance(body, ShareMove) else None
    rollout = replace(
        tally.rollout, stage=body.stage, stage_since=row.at, share_permille=permille
    )
    return replace(tally, rollout=rollout)


def _with_report(tally: _Tally, row: ReportRow) -> _Tally:
    rollout = tally.rollout
    if rollout is None:
        return tally
    if row.body.stage == "shadow":
        return replace(tally, rollout=replace(rollout, shadow_report=row))
    return replace(tally, rollout=replace(rollout, share_report=row))


def _with_notice(tally: _Tally, row: NoticeRow) -> _Tally:
    rollout = tally.rollout
    if rollout is None:
        return tally
    return replace(tally, rollout=replace(rollout, notice=row))


def _reverted(tally: _Tally, body: RevertedMove) -> _Tally:
    cut = _cut_short(tally)
    if body.to in cut.back:
        # Going back down the stack drops what was above the config gone
        # back to, so the next plain revert goes one further down.
        back = cut.back[: len(cut.back) - 1 - cut.back[::-1].index(body.to)]
    else:
        # A revert to a config off the stack can itself be undone.
        back = (*cut.back, body.leaves)
    gone = replace(cut, back=back, out_of_use=cut.out_of_use | {body.leaves})
    made = _made_active(gone, body.to, streak=0)
    # `_made_active` put the config it replaced on the stack; a revert has
    # already set the stack itself.
    return replace(made, back=back)


def _cut_short(tally: _Tally) -> _Tally:
    # An override or a revert ends a rollout, and its candidate is out of use.
    if tally.rollout is None:
        return tally
    return replace(
        tally,
        rollout=None,
        out_of_use=tally.out_of_use | {tally.rollout.candidate},
    )


def _made_active(tally: _Tally, config: str, streak: int) -> _Tally:
    # The config made active is back in use. The one it replaces goes on
    # the stack and stays in use, for the runs already on it.
    back = tally.back if tally.active is None else (*tally.back, tally.active)
    history = tally.history if config in tally.history else (*tally.history, config)
    return replace(
        tally,
        active=config,
        history=history,
        back=back,
        out_of_use=tally.out_of_use - {config},
        streak=streak,
    )
