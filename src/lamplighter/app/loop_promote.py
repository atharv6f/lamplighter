"""`loop promote`: a candidate put in use, after its whole screen and your yes."""

import dataclasses
from collections.abc import Callable, Sequence

from lamplighter.app.candidate_screen import candidate_screen
from lamplighter.app.loop_parts import LoopParts, folder_after_move
from lamplighter.app.loop_try import SHOWN, candidate_type, named_candidate
from lamplighter.core import typed_answer
from lamplighter.ports import (
    Approval,
    CandidateRow,
    Failure,
    MoveRow,
    OverrideBody,
    OverrideRow,
    PromotedMove,
    RolloutRow,
    RolloutState,
    WithdrawnMove,
    refused_rollout_row,
    rollout_state,
    utc_text,
)

NEEDS_TERMINAL = "loop promote asks for your yes, so it needs a terminal."
# The reason an unmeasured promotion's row gives, since you type none.
UNMEASURED_REASON = "An agent's skill with no bench tasks, promoted by hand."
_YOU = Approval(kind="you", rule=None)
# The ledger's refusals that a row landing first can cause.
_RULE_REFUSALS = ("conflict", "invalid_input")


async def promote(
    parts: LoopParts, named: str, override: str | None, unmeasured: bool
) -> int:
    """Make the candidate `named` the config in use, on your typed yes.

    With neither `override` nor `unmeasured`, the candidate must be in
    share with this rollout's share report within limits, and one
    `promoted` row is appended. `override` is your reason to promote it at
    any stage, or not in rollout at all, as an `override` row that names
    it; `unmeasured` does the same for an agent's skill that `loop retype`
    has not given a type.
    Either needs the candidate made from the config in use, since the
    screen shows only its own change. The ledger's rules are checked
    before you are asked, and the row is stamped with the time of your
    yes. A row found in the ledger after a failed answer counts as added.
    Then your folder is written, as `owed_writes` says.
    """
    ask = parts.ask
    if ask is None:
        return parts.refuse(NEEDS_TERMINAL)
    rows = await parts.rollout.rows()
    if isinstance(rows, Failure):
        return parts.refuse(rows.message)
    found = named_candidate(rows, named)
    if isinstance(found, str):
        return parts.refuse(found)
    row = _promotion(parts, rows, found, override, unmeasured)
    if isinstance(row, str):
        return parts.refuse(row)
    refused = refused_rollout_row(rows, row)
    if refused is not None:
        return parts.refuse(refused.message)
    screen = await candidate_screen(parts, rows, found)
    if isinstance(screen, Failure):
        return parts.refuse(screen.message)
    shown = found.body.candidate[:SHOWN]
    if not _yes(parts, ask, rows, found, screen):
        print("Nothing was promoted.", file=parts.out)
        return 1
    # The row was built to be checked before the question; it is in force
    # from your yes.
    row = dataclasses.replace(row, at=utc_text(parts.clock.now()))
    failed = await parts.rollout.append(row)
    if failed is not None:
        again = await parts.rollout.rows()
        if isinstance(again, Failure) or all(r.row_id != row.row_id for r in again):
            return parts.refuse(_while_you_looked(rows, again, found, failed))
        # Otherwise the row was written whole though the answer was a
        # failure, as the ledger allows: the promotion is done, and once.
    print(f"Config {shown} is now in use, promoted by you.", file=parts.out)
    return await folder_after_move(parts, found.body.candidate)


def _yes(
    parts: LoopParts,
    ask: Callable[[str], str | None],
    rows: Sequence[RolloutRow],
    found: CandidateRow,
    screen: str,
) -> bool:
    # Show the screen and ask; only a typed yes says yes.
    print(screen, end="", file=parts.out)
    rollout = rollout_state(rows).rollout
    if rollout is not None and rollout.candidate != found.body.candidate:
        # An override ends the rollout of any other candidate, so the yes
        # is asked knowing it, as `config use` asks it.
        print(
            f"This ends the rollout of {rollout.candidate[:SHOWN]}, at"
            f" {rollout.stage}, and puts it out of use.",
            file=parts.out,
        )
    typed = ask(f"Promote {found.body.candidate[:SHOWN]}? Type yes: ")
    return typed is not None and typed_answer(typed) == "yes"


def _promotion(
    parts: LoopParts,
    rows: Sequence[RolloutRow],
    found: CandidateRow,
    override: str | None,
    unmeasured: bool,
) -> MoveRow | OverrideRow | str:
    state = rollout_state(rows)
    body = found.body
    shown = body.candidate[:SHOWN]
    if override is None and not unmeasured:
        return _promoted(parts, state, found)
    if body.parent != state.active:
        return (
            f"{shown} was made from another config. Propose it again from the"
            " one in use."
        )
    # A retyped skill can go through the gate, so it is measured like any
    # other candidate.
    untyped = candidate_type(rows, found) is None
    if unmeasured != untyped:
        return (
            f"{shown} has no bench tasks of its kind. Promote it with --unmeasured."
            if untyped
            else f"{shown} can be measured. Promote it with --override, or put it"
            " through the gate."
        )
    return OverrideRow(
        kind="override",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        by="you",
        code_revision=parts.revision,
        body=OverrideBody(
            config=body.candidate,
            previous=state.active,
            candidate=body.candidate,
            reason=UNMEASURED_REASON if override is None else override,
            unmeasured=unmeasured,
            approved_by=_YOU,
        ),
    )


def _promoted(
    parts: LoopParts, state: RolloutState, found: CandidateRow
) -> MoveRow | str:
    rollout = state.rollout
    shown = found.body.candidate[:SHOWN]
    # A share report is let in only at share, and a rollout leaves share
    # only by ending.
    report = None if rollout is None else rollout.share_report
    if (
        rollout is None
        or rollout.candidate != found.body.candidate
        or report is None
        or not report.body.within_limits
    ):
        return (
            f"{shown} is not in share with its share report within limits."
            " See lamplighter loop show, or promote it with --override."
        )
    return MoveRow(
        kind="move",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        by="you",
        code_revision=parts.revision,
        body=PromotedMove(
            stage="promoted",
            candidate=found.body.candidate,
            approved_by=_YOU,
            report=report.row_id,
        ),
    )


def _while_you_looked(
    rows: Sequence[RolloutRow],
    again: Sequence[RolloutRow] | Failure,
    found: CandidateRow,
    failed: Failure,
) -> str:
    # Say what landed while the screen was read, when a rule of the ledger
    # refused because of it; otherwise the ledger's own answer.
    if isinstance(again, Failure) or failed.kind not in _RULE_REFUSALS:
        return failed.message
    shown = found.body.candidate[:SHOWN]
    for row in again[len(rows) :]:
        if not isinstance(row, MoveRow) or row.body.candidate != found.body.candidate:
            continue
        if isinstance(row.body, WithdrawnMove):
            return (
                f"Candidate {shown} left rollout while you looked: withdrawn,"
                f" {row.body.why}. Nothing was promoted."
            )
        if isinstance(row.body, PromotedMove):
            by = "the wait" if row.body.approved_by.kind == "wait" else "you"
            return f"Candidate {shown} was promoted by {by} while you looked."
    if len(again) > len(rows):
        return (
            f"{failed.message} Another row landed while you looked. Nothing was"
            " promoted."
        )
    return failed.message
