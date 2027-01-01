"""The loop's moves you make: promote a candidate, withdraw one, go back.

Each appends the one row its `loop` command appends to the rollout's
ledger, written by you, and a promotion or a go back then writes your
folder as `owed_writes` says, as `loop promote` and `loop revert` do.
Each plan reads the loop as `improvement.get` does (see `improvement.py`).

A repeat after a kill between the row and the note of the act finds the
row's own end state: the candidate's mark, or the config to go back to,
has moved, so a promotion or a go back is refused with
`changed_since_shown`, and a withdrawal finds the candidate withdrawn and
is done. A file of your folder whose write fails is left owed: the
`done_file` is not marked, so the next `config` or `loop` command writes
it again and says why. The result has no field to say it in.

What a handler expects to fail, and what each becomes:
- A part of the loop does not read: `bad_request`, as in `improvement.py`.
- The candidate named is not one: `no_such`.
- `candidate.promote` of a candidate whose share report is not in, or not
  within limits: `stage_not_done`. Its mark moved since you saw it:
  `changed_since_shown`.
- `candidate.promote` not measured of a candidate made from another
  config, or that has bench tasks of its kind: `bad_request`.
- `candidate.withdraw` of a candidate that is in use or was: `bad_request`,
  as the contract gives the press no other reason.
- `improvement.go_back` to a config that is not the one before:
  `changed_since_shown`.
- A row that lands between the read and the append, so the ledger's
  rules refuse ours: `changed_since_shown`, or `bad_request` for a
  withdrawal.
- The rollout's rows or the stored configs cannot be read, or the ledger
  fails: the service's own stores failed, a fault.
"""

import dataclasses
import hashlib
from collections.abc import Awaitable, Callable, Mapping, Sequence

from lamplighter.app.candidate_records import candidate_evidence, candidate_record
from lamplighter.app.folder_writes import owed_writes
from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.improvement import LoopNow, loop_now
from lamplighter.app.link.wire_improvement import ImprovementParts
from lamplighter.app.loop_promote import UNMEASURED_REASON
from lamplighter.app.loop_try import SHOWN, candidate_type
from lamplighter.core.link import Difference, marked
from lamplighter.core.link.levels_loop import VERSION
from lamplighter.ports import (
    Approval,
    CandidateRow,
    Failure,
    MoveBody,
    MoveRow,
    OverrideBody,
    OverrideRow,
    PromotedMove,
    RevertedMove,
    RolloutRow,
    RolloutState,
    WithdrawnMove,
    canonical_json,
    refused_rollout_row,
    rollout_state,
    utc_text,
    waits_for_a_trial,
)
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CandidatePromoteParams,
    CandidatePromoteReturns,
    CandidateWithdrawParams,
    CandidateWithdrawReturns,
    ImprovementGoBackParams,
    ImprovementGoBackReturns,
    MarkedText,
)

_YOU = Approval(kind="you", rule=None)
# The ledger's refusals that a row landing first can cause.
_RULE_REFUSALS = ("conflict", "invalid_input")
_NO_SUCH = "No candidate has that id."
_CHANGED = "It changed since you saw it. Look again."

# What a move's write gives: the result, a refusal, or a store's failure.
type _Write = Callable[[], Awaitable[object]]


async def candidate_promote(
    context: LinkContext, params: CandidatePromoteParams, client: str
) -> Plan | Refusal | Failure:
    """Plan to put a candidate in use, after its trial or, named so, without one.

    After its trial, it must be the candidate in share with its share
    report in and within limits, and a `promoted` row is appended. Not
    measured, it must be made from the config in use and have no bench
    tasks of its kind, and an `override` row that names it is appended,
    as `loop promote --unmeasured` does; it ends any rollout in progress.
    """
    del client
    parts = context.own.get(ImprovementParts)
    now = await loop_now(parts)
    if not isinstance(now, LoopNow):
        return now
    found = _candidate_row(now.rows, params.candidate)
    if found is None:
        return refusal("no_such", _NO_SUCH)
    state = rollout_state(now.rows)
    evidence = candidate_evidence(now.rows, now.ledger, found.body.candidate)
    record = candidate_record(now.rows, state, found, evidence)
    # Checked before the stage, so a candidate that moved since you saw it,
    # by this same act too, is refused as changed.
    if record.candidate_rev != params.candidate_rev:
        return refusal("changed_since_shown", _CHANGED)
    row = (
        _not_measured(parts, now, state, found)
        if params.not_measured
        else _promoted(parts, now, state, found)
    )
    if isinstance(row, Refusal):
        return row
    refused = refused_rollout_row(now.rows, row)
    if refused is not None:
        return refusal("bad_request", refused.message)
    result = CandidatePromoteReturns(active=found.body.candidate, at_pos=0)
    return Plan(
        way=Written(_moved(parts, now, row, result)),
        state=record.candidate_rev,
        statement=_promote_lines(state, found, params.not_measured),
        differences=(Difference(VERSION, None, found.body.candidate),),
    )


async def candidate_withdraw(
    context: LinkContext, params: CandidateWithdrawParams, client: str
) -> Plan | Refusal | Failure:
    """Plan to put a candidate away, in one `withdrawn` row.

    It is the one in rollout, which comes off your jobs, or one that still
    waits for its trial. It takes power away, so it is a press. A candidate
    already withdrawn is done with nothing written, so a repeat after a
    kill is done too.
    """
    del client
    parts = context.own.get(ImprovementParts)
    now = await loop_now(parts)
    if not isinstance(now, LoopNow):
        return now
    found = _candidate_row(now.rows, params.candidate)
    if found is None:
        return refusal("no_such", _NO_SUCH)
    config = found.body.candidate
    result = CandidateWithdrawReturns(at_pos=0)
    state = _hashed([config, _stage_of(now.rows, config)])
    if _withdrawn(now.rows, config):
        return Plan(way=Written(_given(result)), state=state)
    standing = rollout_state(now.rows)
    rollout = standing.rollout
    in_rollout = rollout is not None and rollout.candidate == config
    if not in_rollout and not waits_for_a_trial(standing, config):
        return refusal(
            "bad_request",
            f"Candidate {config[:SHOWN]} is in use, or was. Go back from it instead.",
        )
    row = _move_row(
        parts,
        now,
        WithdrawnMove(stage="withdrawn", candidate=config, approved_by=_YOU, why="you"),
    )
    return Plan(way=Written(_withdraw(now, row, config, result)), state=state)


async def improvement_go_back(
    context: LinkContext, params: ImprovementGoBackParams, client: str
) -> Plan | Refusal | Failure:
    """Plan to make the config before the one in use active again.

    `to` must be that config, as `improvement.get` named it. One
    `reverted` row is appended, as `loop revert` does, and it ends any
    rollout in progress; the config left is out of use for good.
    """
    del client
    parts = context.own.get(ImprovementParts)
    now = await loop_now(parts)
    if not isinstance(now, LoopNow):
        return now
    state = rollout_state(now.rows)
    active, back = state.active, state.revert_to
    if active is None or back is None or params.to != back:
        return refusal("changed_since_shown", _CHANGED)
    row = _move_row(
        parts,
        now,
        RevertedMove(
            stage="reverted",
            candidate=None,
            approved_by=_YOU,
            to=back,
            leaves=active,
        ),
    )
    result = ImprovementGoBackReturns(active=back, at_pos=0)
    return Plan(
        way=Written(_moved(parts, now, row, result)),
        state=_hashed([active, back]),
        statement=_go_back_lines(state, back, active),
        differences=(Difference(VERSION, active, back),),
    )


def _candidate_row(rows: Sequence[RolloutRow], config: str) -> CandidateRow | None:
    return next(
        (
            row
            for row in rows
            if isinstance(row, CandidateRow) and row.body.candidate == config
        ),
        None,
    )


def _promoted(
    parts: ImprovementParts, now: LoopNow, state: RolloutState, found: CandidateRow
) -> MoveRow | Refusal:
    # A share report is let in only at share, and a rollout leaves share
    # only by ending.
    rollout = state.rollout
    config = found.body.candidate
    report = None if rollout is None else rollout.share_report
    if (
        rollout is None
        or rollout.candidate != config
        or report is None
        or not report.body.within_limits
    ):
        return refusal(
            "stage_not_done",
            f"Candidate {config[:SHOWN]} has not finished its trial within limits.",
        )
    return _move_row(
        parts,
        now,
        PromotedMove(
            stage="promoted",
            candidate=config,
            approved_by=_YOU,
            report=report.row_id,
        ),
    )


def _not_measured(
    parts: ImprovementParts, now: LoopNow, state: RolloutState, found: CandidateRow
) -> OverrideRow | Refusal:
    # Put in use with no trial: only a change of the config in use, as the
    # page shows only its own change, and only one that has no trial to
    # run, as `loop promote --unmeasured` asks.
    body = found.body
    shown = body.candidate[:SHOWN]
    if state.active is None or body.parent != state.active:
        return refusal(
            "bad_request",
            f"Candidate {shown} was made from another config. Propose it again"
            " from the one in use.",
        )
    if candidate_type(now.rows, found) is not None:
        return refusal(
            "bad_request",
            f"Candidate {shown} has bench tasks of its kind, so it goes through"
            " its trial.",
        )
    return OverrideRow(
        kind="override",
        row_id=parts.ids.new_id(),
        at=_now(now),
        by="you",
        code_revision=parts.revision,
        body=OverrideBody(
            config=body.candidate,
            previous=state.active,
            candidate=body.candidate,
            reason=UNMEASURED_REASON,
            unmeasured=True,
            approved_by=_YOU,
        ),
    )


def _move_row(parts: ImprovementParts, now: LoopNow, body: MoveBody) -> MoveRow:
    return MoveRow(
        kind="move",
        row_id=parts.ids.new_id(),
        at=_now(now),
        by="you",
        code_revision=parts.revision,
        body=body,
    )


def _moved(
    parts: ImprovementParts,
    now: LoopNow,
    row: MoveRow | OverrideRow,
    result: object,
) -> _Write:
    # The write of a move of the config in use: its row, then your folder.
    async def write() -> object:
        appended = await _appended(now, row, "changed_since_shown")
        if appended is not None:
            return appended
        rows = await now.read.rollout.rows()
        if isinstance(rows, Failure):
            return rows
        folder = parts.folder
        writes = await owed_writes(
            rows, now.read.configs, folder.own_dir, folder.done_file, parts.ids
        )
        # Files that failed are left owed: see the module's docstring.
        return writes if isinstance(writes, Failure) else result

    return write


def _withdraw(now: LoopNow, row: MoveRow, config: str, result: object) -> _Write:
    async def write() -> object:
        appended = await _appended(now, row, "bad_request")
        if isinstance(appended, Refusal):
            rows = await now.read.rollout.rows()
            if isinstance(rows, Failure):
                return rows
            # Withdrawn by another while you pressed is the end you asked for.
            return result if _withdrawn(rows, config) else appended
        return result if appended is None else appended

    return write


def _given(result: object) -> _Write:
    # Already as asked: nothing is written.
    async def write() -> object:
        return result

    return write


async def _appended(
    now: LoopNow, row: MoveRow | OverrideRow, landed_first: str
) -> Refusal | Failure | None:
    # Append the row, stamped with the time of the write. A failed answer
    # with the row found whole in the ledger counts as added, as the
    # ledger allows. A rule's refusal means another row landed first.
    stamped = dataclasses.replace(row, at=_now(now))
    failed = await now.read.rollout.append(stamped)
    if failed is None:
        return None
    again = await now.read.rollout.rows()
    if isinstance(again, Failure):
        return again
    if any(each.row_id == stamped.row_id for each in again):
        return None
    if failed.kind in _RULE_REFUSALS:
        return refusal(landed_first, _CHANGED)
    return failed


def _withdrawn(rows: Sequence[RolloutRow], config: str) -> bool:
    return _stage_of(rows, config) == "withdrawn"


def _stage_of(rows: Sequence[RolloutRow], config: str) -> str | None:
    # The candidate's last move, if it has one.
    moves = [
        row.body.stage
        for row in rows
        if isinstance(row, MoveRow) and row.body.candidate == config
    ]
    return moves[-1] if moves else None


def _promote_lines(
    state: RolloutState, found: CandidateRow, not_measured: bool
) -> tuple[MarkedText, ...]:
    body = found.body
    surface = body.surface.replace("_", " ")
    lines = [
        f"The change to the {surface} {body.target} goes in use for every later"
        f" run, as candidate {body.candidate[:SHOWN]}."
    ]
    if not_measured:
        lines.append("Not measured.")
    rollout = state.rollout
    if rollout is not None and rollout.candidate != body.candidate:
        lines.append(
            f"This ends the rollout of candidate {rollout.candidate[:SHOWN]}, at"
            f" {rollout.stage}, and puts it out of use."
        )
    return tuple(marked(line, "harness") for line in lines)


def _go_back_lines(
    state: RolloutState, back: str, leaves: str
) -> tuple[MarkedText, ...]:
    lines = [
        f"Config {back[:SHOWN]} comes back in use for every later run.",
        f"Config {leaves[:SHOWN]} is out of use for good.",
    ]
    rollout = state.rollout
    if rollout is not None:
        lines.append(f"This ends the rollout of candidate {rollout.candidate[:SHOWN]}.")
    return tuple(marked(line, "harness") for line in lines)


def _now(now: LoopNow) -> str:
    # A row is built at the plan to be checked against the ledger's rules,
    # and stamped again at the write, when it is in force.
    return utc_text(now.read.clock.now())


def _hashed(value: JsonValue) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


ACTS: Mapping[str, ActRow] = {
    "candidate.promote": ActRow(handler=candidate_promote),
    "candidate.withdraw": ActRow(handler=candidate_withdraw),
    "improvement.go_back": ActRow(handler=improvement_go_back),
}
