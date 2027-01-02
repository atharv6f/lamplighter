"""The rules a row keeps to enter the rollout ledger, shared by every adapter.

A row is read back with the same shape check that lets it in, so no row
that was let in can make the ledger unreadable. The rules are tried in
order and the first that applies answers.
"""

from collections.abc import Callable, Sequence

from lamplighter.ports.failure import Failure, FailureKind
from lamplighter.ports.json_text import canonical_json, read_saved_json
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.plain import from_plain
from lamplighter.ports.rollout_ledger import (
    GATE_PASS_VERSION,
    CandidateRow,
    GatePassedMove,
    MoveRow,
    NoticeRow,
    OverrideRow,
    PromotedMove,
    ProposalRefusedRow,
    ReportRow,
    RevertedMove,
    RolloutRow,
    ShadowMove,
    ShareMove,
    SourceRow,
    TagRow,
    WithdrawnMove,
)
from lamplighter.ports.rollout_shape import shape_fault
from lamplighter.ports.rollout_state import (
    Rollout,
    RolloutState,
    rollout_state,
    waits_for_a_trial,
    withdrawn_untried,
)
from lamplighter.ports.screen_gate import screen_gate_fault

SOURCE = "rollout_ledger"
_ROWS: dict[str, type[RolloutRow]] = {
    "candidate": CandidateRow,
    "proposal_refused": ProposalRefusedRow,
    "tag": TagRow,
    "source": SourceRow,
    "override": OverrideRow,
    "move": MoveRow,
    "report": ReportRow,
    "notice": NoticeRow,
}

type _Rule = Callable[[Sequence[RolloutRow], RolloutState, RolloutRow], Failure | None]


def read_rollout_row(text: str) -> RolloutRow:
    """Give the row a line holds. Raises ValueError unless it is a ledger's row."""
    plain = read_saved_json(text)
    kind = plain.get("kind") if isinstance(plain, dict) else None
    if not isinstance(kind, str) or kind not in _ROWS:
        raise ValueError(f"{kind!r} is not a kind of row")
    row = from_plain(_ROWS[kind], _with_later_fields(plain))
    fault = shape_fault(row)
    if fault is not None:
        raise ValueError(fault)
    return row


def _with_later_fields(plain: JsonValue) -> JsonValue:
    # A gate pass of the first version was written before the screen's
    # facts were kept, and an older override before a chat could put a
    # skill in use, so each reads with none.
    if not isinstance(plain, dict):
        return plain
    body = plain.get("body")
    if (
        plain.get("v") == 1
        and isinstance(body, dict)
        and body.get("stage") == "gate_passed"
        and "screen" not in body
    ):
        return {**plain, "body": {**body, "screen": None}}
    if (
        plain.get("kind") == "override"
        and isinstance(body, dict)
        and "from_chat" not in body
    ):
        return {**plain, "body": {**body, "from_chat": None}}
    return plain


def rollout_row_text(row: RolloutRow) -> str:
    """Give the one line a row is written as, without its newline."""
    return canonical_json(row)


def unreadable_rollout_line(text: str) -> str:
    """Say what is wrong with a whole line that is not a row, after `Line N of FILE`.

    A row's `v` grows whenever its shape grows, so a line of a higher `v`
    was written by a newer build, and an older one cannot read it. An
    override kept its `v` when it got `from_chat`.
    """
    try:
        plain = read_saved_json(text)
    except ValueError:
        plain = None
    if not isinstance(plain, dict):
        return "is not a row of this ledger"
    v = plain.get("v")
    if type(v) is int and v > _newest_version(plain):
        return "was written by a newer build. Run the newer build"
    return "is not a row of this ledger"


def _newest_version(plain: dict[str, JsonValue]) -> int:
    # Only a gate pass has reached its second version, so a tag at the
    # second is as new to this build as a gate pass at the third.
    body = plain.get("body")
    if isinstance(body, dict) and body.get("stage") == "gate_passed":
        return GATE_PASS_VERSION
    return 1


def refused_rollout_row(rows: Sequence[RolloutRow], row: RolloutRow) -> Failure | None:
    """Give why the row may not be added after these rows, or None.

    The rules, in order: the row's shape; a row id already used; then, by
    kind, a candidate stored twice or made from a config not active, or from
    outside on a surface other than a skill; a move or override approved by
    something its writer may not claim; an override not by you or that does
    not replace the active config; a move of no stored candidate; a gate
    pass during a rollout, of a candidate withdrawn before it passed, twice
    at one code revision, on decisions that do not keep it against the
    active config, or at another code revision, where a change to the screen
    is kept by the screen's own rule and only it keeps the screen's facts; a
    step of a candidate not in rollout, except a withdrawal of one that
    still waits for its trial; a step at another code revision than its
    gate, or out of its stage's order; a promotion by a rule, or by a wait
    that did not run its course; a revert from a config not active or to one
    never active; and a report or notice
    that is not this rollout's next one.
    """
    try:
        read_rollout_row(rollout_row_text(row))
    except ValueError as error:
        return _refused("invalid_input", f"The row is not one of the ledger's: {error}")
    if any(r.row_id == row.row_id for r in rows):
        return _refused("conflict", f"The row id {row.row_id} is already used.")
    state = rollout_state(rows)
    for rule in _RULES:
        found = rule(rows, state, row)
        if found is not None:
            return found
    return None


def _candidate_rules(
    rows: Sequence[RolloutRow], state: RolloutState, row: RolloutRow
) -> Failure | None:
    if not isinstance(row, CandidateRow):
        return None
    body = row.body
    if candidate_row(rows, body.candidate) is not None:
        return _refused("conflict", f"Candidate {_short(body.candidate)} is stored.")
    if body.parent != state.active:
        return _refused(
            "conflict",
            f"Candidate {_short(body.candidate)} was made from config"
            f" {_short(body.parent)}, and {_active(state)} is active.",
        )
    if body.from_outside and body.surface != "skill":
        return _refused(
            "invalid_input",
            "A candidate made from runs that read outside text may change"
            " only a skill.",
        )
    return None


def _approval_rule(
    rows: Sequence[RolloutRow], state: RolloutState, row: RolloutRow
) -> Failure | None:
    if not isinstance(row, (OverrideRow, MoveRow)):
        return None
    kind = row.body.approved_by.kind
    if (kind == "you") == (row.by == "service"):
        return _refused(
            "invalid_input",
            f"A row written by {row.by} cannot be approved by {kind}: only you"
            " approve at a command, and only the service by a rule or the wait.",
        )
    return None


def _override_rule(
    rows: Sequence[RolloutRow], state: RolloutState, row: RolloutRow
) -> Failure | None:
    if not isinstance(row, OverrideRow):
        return None
    body = row.body
    if body.approved_by.kind != "you":
        return _refused("invalid_input", "Only you approve an override.")
    if body.config == state.active:
        return _refused(
            "invalid_input", f"Config {_short(body.config)} is active already."
        )
    if body.previous != state.active:
        return _refused(
            "invalid_input",
            f"The override replaces {_named_config(body.previous)}, and"
            f" {_active(state)} is active.",
        )
    return None


def _candidate_of_move_rule(
    rows: Sequence[RolloutRow], state: RolloutState, row: RolloutRow
) -> Failure | None:
    if not isinstance(row, MoveRow):
        return None
    candidate = row.body.candidate
    if isinstance(row.body, RevertedMove):
        if candidate is not None:
            return _refused("invalid_input", "A revert names no candidate.")
        return None
    if candidate is None or candidate_row(rows, candidate) is None:
        return _refused(
            "invalid_input", f"No candidate {_short(candidate)} is in the ledger."
        )
    return None


def _gate_passed_rules(
    rows: Sequence[RolloutRow], state: RolloutState, row: RolloutRow
) -> Failure | None:
    if not isinstance(row, MoveRow) or not isinstance(row.body, GatePassedMove):
        return None
    body = row.body
    if state.rollout is not None:
        return _refused(
            "conflict",
            f"Candidate {_short(state.rollout.candidate)} is in rollout.",
        )
    if withdrawn_untried(rows, body.candidate):
        return _refused(
            "conflict",
            f"Candidate {_short(body.candidate)} was withdrawn before its trial ended.",
        )
    if any(_gate_passed_at(r, body.candidate, row.code_revision) for r in rows):
        return _refused(
            "conflict",
            f"Candidate {_short(body.candidate)} passed the gate at code"
            f" {row.code_revision} already.",
        )
    return (
        _gate_screen_fault(rows, body)
        or _gate_decisions_fault(body)
        or _gate_baseline_fault(rows, state, row, body)
    )


def _gate_screen_fault(
    rows: Sequence[RolloutRow], body: GatePassedMove
) -> Failure | None:
    # The rule of a move's candidate ran first, so it is named.
    found = candidate_row(rows, body.candidate or "")
    changes_screen = (
        found is not None
        and found.body.surface == "settings"
        and found.body.target == "screen"
    )
    if changes_screen != (body.screen is not None):
        # A pass of another change judged by the screen's rule would need
        # no keep, so the facts come only with a change to the screen.
        return _refused(
            "invalid_input",
            "A gate pass keeps the screen's facts exactly when its candidate"
            " changes [screen].",
        )
    return None


def _gate_decisions_fault(body: GatePassedMove) -> Failure | None:
    if body.screen is not None:
        fault = screen_gate_fault(body, body.screen)
        return None if fault is None else _refused("invalid_input", fault)
    if body.held_out.outcome != "keep" or body.held_out.split != "held_out":
        return _refused("invalid_input", "The held-out decision is not a keep.")
    if body.dev.outcome == "reject":
        return _refused("invalid_input", "The dev decision is a reject.")
    if max(body.dev.guard_down, body.held_out.guard_down) >= body.guard_margin:
        return _refused(
            "invalid_input",
            f"The guard is down by {body.guard_margin} or more on a side.",
        )
    return None


def _gate_baseline_fault(
    rows: Sequence[RolloutRow],
    state: RolloutState,
    row: MoveRow,
    body: GatePassedMove,
) -> Failure | None:
    # The rule of a move's candidate ran first, so it is named.
    found = candidate_row(rows, body.candidate or "")
    parent = None if found is None else found.body.parent
    if parent != state.active or body.held_out.config_ids != (
        state.active,
        body.candidate,
    ):
        # A candidate's own config can become active by an override or a
        # revert while its row stands, and a keep against itself proves
        # nothing.
        return _refused(
            "conflict",
            f"The held-out decision is not of candidate {_short(body.candidate)}"
            f" against {_active(state)}, the active config.",
        )
    if {body.dev.code_revision, body.held_out.code_revision} != {row.code_revision}:
        return _refused(
            "conflict",
            "The decisions were made at another code revision than"
            f" {row.code_revision}.",
        )
    return None


def _rollout_step_rules(
    rows: Sequence[RolloutRow], state: RolloutState, row: RolloutRow
) -> Failure | None:
    if not isinstance(row, MoveRow) or not isinstance(
        row.body, (ShadowMove, ShareMove, PromotedMove, WithdrawnMove)
    ):
        return None
    rollout = state.rollout
    if rollout is None or rollout.candidate != row.body.candidate:
        if isinstance(row.body, WithdrawnMove) and waits_for_a_trial(
            state, row.body.candidate
        ):
            return None
        return _refused(
            "conflict",
            f"Candidate {_short(row.body.candidate)} is not in rollout.",
        )
    if (
        not isinstance(row.body, WithdrawnMove)
        and row.code_revision != rollout.gate_passed.code_revision
    ):
        return _refused(
            "conflict",
            f"Candidate {_short(rollout.candidate)} passed the gate at code"
            f" {rollout.gate_passed.code_revision}, not {row.code_revision}.",
        )
    return _stage_order_fault(rollout, row.body)


def _stage_order_fault(
    rollout: Rollout, body: ShadowMove | ShareMove | PromotedMove | WithdrawnMove
) -> Failure | None:
    if isinstance(body, ShadowMove) and rollout.stage != "gate_passed":
        return _out_of_order(rollout, body.stage)
    if isinstance(body, ShareMove) and (
        rollout.stage != "shadow" or not _passed(rollout.shadow_report, body.report)
    ):
        return _out_of_order(rollout, body.stage)
    if isinstance(body, PromotedMove) and (
        rollout.stage != "share" or not _passed(rollout.share_report, body.report)
    ):
        return _out_of_order(rollout, body.stage)
    return None


def _promotion_rules(
    rows: Sequence[RolloutRow], state: RolloutState, row: RolloutRow
) -> Failure | None:
    if not isinstance(row, MoveRow) or not isinstance(row.body, PromotedMove):
        return None
    kind = row.body.approved_by.kind
    if kind not in ("you", "wait"):
        return _refused("invalid_input", "A promotion is approved by you or the wait.")
    if kind == "wait":
        return _wait_fault(rows, state, row)
    return None


def _wait_fault(
    rows: Sequence[RolloutRow], state: RolloutState, row: MoveRow
) -> Failure | None:
    # `_rollout_step_rules` ran first, so the rollout and its share report
    # are there.
    rollout = state.rollout
    report = None if rollout is None else rollout.share_report
    notice = None if rollout is None else rollout.notice
    candidate = candidate_row(rows, row.body.candidate or "")
    if (
        report is None
        or not report.body.wait
        or notice is None
        or notice.body.promote_after > row.at
        or state.streak < report.body.streak_needed
        or candidate is None
        or candidate.body.from_outside
        or candidate.body.surface == "tool_description"
    ):
        return _refused(
            "invalid_input",
            "The wait has not run its course, or does not apply to this candidate.",
        )
    return None


def _revert_rule(
    rows: Sequence[RolloutRow], state: RolloutState, row: RolloutRow
) -> Failure | None:
    if not isinstance(row, MoveRow) or not isinstance(row.body, RevertedMove):
        return None
    body = row.body
    if body.leaves != state.active:
        return _refused(
            "invalid_input",
            f"The revert leaves {_short(body.leaves)}, and {_active(state)} is active.",
        )
    # The shape refuses a revert to the config it leaves, which is the
    # active one, so only a config never active is left to refuse.
    if body.to not in state.history:
        return _refused(
            "invalid_input",
            f"Config {_short(body.to)} was never active before the active one.",
        )
    return None


def _report_rule(
    rows: Sequence[RolloutRow], state: RolloutState, row: RolloutRow
) -> Failure | None:
    if not isinstance(row, ReportRow):
        return None
    rollout = state.rollout
    body = row.body
    if (
        rollout is None
        or rollout.candidate != body.candidate
        or rollout.stage != body.stage
    ):
        return _refused(
            "conflict",
            f"Candidate {_short(body.candidate)} is not in rollout at {body.stage}.",
        )
    earlier = rollout.shadow_report if body.stage == "shadow" else rollout.share_report
    if earlier is not None:
        return _refused(
            "conflict", f"This rollout has its {body.stage} report, {earlier.row_id}."
        )
    return None


def _notice_rule(
    rows: Sequence[RolloutRow], state: RolloutState, row: RolloutRow
) -> Failure | None:
    if not isinstance(row, NoticeRow):
        return None
    rollout = state.rollout
    report = None if rollout is None else rollout.share_report
    if (
        rollout is None
        or report is None
        or rollout.candidate != row.body.candidate
        or report.row_id != row.body.report
        or not report.body.wait
    ):
        return _refused(
            "conflict",
            "The notice is not of this rollout's share report with the wait.",
        )
    if rollout.notice is not None:
        return _refused(
            "conflict", f"This rollout has its notice, {rollout.notice.row_id}."
        )
    return None


# In the order the ledger's rules are written, after the shape and the row id.
_RULES: tuple[_Rule, ...] = (
    _candidate_rules,
    _approval_rule,
    _override_rule,
    _candidate_of_move_rule,
    _gate_passed_rules,
    _rollout_step_rules,
    _promotion_rules,
    _revert_rule,
    _report_rule,
    _notice_rule,
)


def candidate_row(rows: Sequence[RolloutRow], candidate: str) -> CandidateRow | None:
    """Give the row that made `candidate`, or None. The rules allow one at most."""
    return next(
        (
            r
            for r in rows
            if isinstance(r, CandidateRow) and r.body.candidate == candidate
        ),
        None,
    )


def _gate_passed_at(row: RolloutRow, candidate: str | None, revision: str) -> bool:
    return (
        isinstance(row, MoveRow)
        and isinstance(row.body, GatePassedMove)
        and row.body.candidate == candidate
        and row.code_revision == revision
    )


def _passed(report: ReportRow | None, report_id: str) -> bool:
    return (
        report is not None and report.row_id == report_id and report.body.within_limits
    )


def _out_of_order(rollout: Rollout, stage: str) -> Failure:
    return _refused(
        "invalid_input",
        f"Candidate {_short(rollout.candidate)} is at {rollout.stage}, and {stage}"
        " needs the stage before it with its report within limits.",
    )


def _active(state: RolloutState) -> str:
    return _named_config(state.active)


def _named_config(config: str | None) -> str:
    return "no config" if config is None else f"config {_short(config)}"


def _short(config: str | None) -> str:
    return "none" if config is None else config[:8]


def _refused(kind: FailureKind, message: str) -> Failure:
    return Failure(kind=kind, effect="none", message=message, source=SOURCE)
