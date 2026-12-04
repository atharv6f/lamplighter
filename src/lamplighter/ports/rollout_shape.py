"""The shape a rollout row must have, field by field, before any rule reads it."""

import re

from lamplighter.ports.rollout_ledger import (
    GATE_PASS_VERSION,
    Approval,
    CandidateBody,
    CandidateRow,
    GatePassedMove,
    GateScreen,
    GateSide,
    MoveBody,
    MoveRow,
    NoticeRow,
    OverrideBody,
    OverrideRow,
    PromotedMove,
    ProposalRefusedRow,
    Proposer,
    ReportBody,
    ReportRow,
    RevertedMove,
    RolloutRow,
    ShareMove,
    SourceRow,
    Surface,
    TagRow,
)
from lamplighter.ports.screen import MOST_SCORE_PPM
from lamplighter.ports.value_rules import is_hash, is_id, is_time_text

MOST_REASON = 600
# A case's id is the first 16 hex characters of a SHA-256.
_CASE_ID = re.compile(r"[0-9a-f]{16}")
# A failure type, a bench task and a skill are named the same way: small
# letters, digits and hyphens, a letter or digit first.
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
# A tool and a settings table are named with underscores.
_TOOL_OR_TABLE = re.compile(r"[a-z][a-z0-9_]{0,39}")
_RULE = re.compile(r"[a-z][a-z0-9_]{0,39}")
# A commit's 40 hex characters, maybe with a mark for changed files, or
# `unknown`.
_REVISION = re.compile(r"[0-9a-z][0-9a-z+.]{0,63}")
_INSTRUCTIONS = "AGENTS.md"
_MOST_MODEL = 128


def shape_fault(row: RolloutRow) -> str | None:
    """Say what in the row does not have its shape, or None."""
    newest = GATE_PASS_VERSION if _is_gate_pass(row) else 1
    if row.v not in range(1, newest + 1):
        return f"version {row.v}"
    if row.v == 1 and _screen_of(row) is not None:
        return "a gate pass of the first version, which kept no screen"
    if not is_id(row.row_id) or not is_time_text(row.at):
        return "a row id or a time of the wrong form"
    if _REVISION.fullmatch(row.code_revision) is None:
        return f"the code revision {row.code_revision[:64]!r}"
    return _body_fault(row)


def _body_fault(row: RolloutRow) -> str | None:
    if isinstance(row, CandidateRow):
        return _candidate_fault(row.body)
    if isinstance(row, ProposalRefusedRow):
        body = row.body
        return (
            _type_fault(body.failure_type)
            or _target_fault(body.surface, body.target)
            or _cases_fault(body.cases)
            or _proposer_fault(body.proposer)
            or _text_fault("why", body.why)
        )
    if isinstance(row, TagRow):
        return _tag_fault(row)
    if isinstance(row, SourceRow):
        if _NAME.fullmatch(row.body.task) is None:
            return f"the task name {row.body.task[:64]!r}"
        return _cases_fault(row.body.cases) or (
            None if row.body.cases else "a source of no case"
        )
    if isinstance(row, OverrideRow):
        return _override_fault(row.body)
    if isinstance(row, MoveRow):
        return _approval_fault(row.body.approved_by) or _move_fault(row.body)
    if isinstance(row, ReportRow):
        return _report_fault(row.body)
    return _notice_fault(row)


def _candidate_fault(body: CandidateBody) -> str | None:
    if not (is_hash(body.candidate) and is_hash(body.parent)):
        return "a candidate or parent that is not a config id"
    if body.candidate == body.parent:
        return "a candidate that is its own parent"
    if body.replaces_sha256 is not None and not is_hash(body.replaces_sha256):
        return "a replaced text's hash of the wrong form"
    # An agent's skill with no type is unmeasured, and only that.
    unmeasured = body.proposer.kind == "agent" and body.surface == "skill"
    if body.unmeasured != (body.failure_type is None) or (
        body.unmeasured and not unmeasured
    ):
        return "unmeasured is true only for an agent's skill with no type"
    return (
        (None if body.failure_type is None else _type_fault(body.failure_type))
        or _target_fault(body.surface, body.target)
        or _cases_fault(body.cases)
        or _proposer_fault(body.proposer)
        or _text_fault("reason", body.reason)
        or (
            None
            if body.check_note is None
            else _text_fault("check_note", body.check_note)
        )
    )


def _tag_fault(row: TagRow) -> str | None:
    case, candidate = row.body.case, row.body.candidate
    if (case is None) == (candidate is None):
        return "a tag of a case or a candidate, and never both"
    if case is not None and _CASE_ID.fullmatch(case) is None:
        return f"the case id {case[:64]!r}"
    if candidate is not None and not is_hash(candidate):
        return "a tagged candidate that is not a config id"
    return _type_fault(row.body.failure_type)


def _override_fault(body: OverrideBody) -> str | None:
    if not is_hash(body.config) or (
        body.previous is not None and not is_hash(body.previous)
    ):
        return "an override of a config id of the wrong form"
    if body.candidate is not None and body.candidate != body.config:
        return "an override whose candidate is not the config it makes active"
    if body.unmeasured and body.candidate is None:
        return "an unmeasured override of no candidate"
    return _approval_fault(body.approved_by) or _text_fault("reason", body.reason)


def _move_fault(body: MoveBody) -> str | None:
    if body.candidate is not None and not is_hash(body.candidate):
        return "a moved candidate that is not a config id"
    if isinstance(body, GatePassedMove):
        if body.guard_margin < 1:
            return "a guard margin under 1"
        return (
            _side_fault(body.dev)
            or _side_fault(body.held_out)
            or (None if body.screen is None else _screen_fault(body.screen))
        )
    if isinstance(body, ShareMove):
        if not 1 <= body.share_permille <= 1000:
            return f"a share of {body.share_permille} thousandths"
        return None if is_id(body.report) else "a report id of the wrong form"
    if isinstance(body, PromotedMove):
        return None if is_id(body.report) else "a report id of the wrong form"
    if isinstance(body, RevertedMove) and not (
        is_hash(body.to) and is_hash(body.leaves) and body.to != body.leaves
    ):
        return "a revert between config ids of the wrong form"
    return None


def _side_fault(side: GateSide) -> str | None:
    if not is_id(side.row_id) or _NAME.fullmatch(side.experiment) is None:
        return "a decision's row id or experiment of the wrong form"
    if len(side.config_ids) != 2 or not all(is_hash(c) for c in side.config_ids):
        return "a decision without its two config ids"
    if not is_hash(side.rule_hash) or _REVISION.fullmatch(side.code_revision) is None:
        return "a decision's rule hash or code revision of the wrong form"
    if side.guard_down < 0:
        return "a guard count under 0"
    return None


def _is_gate_pass(row: RolloutRow) -> bool:
    return isinstance(row, MoveRow) and isinstance(row.body, GatePassedMove)


def _screen_of(row: RolloutRow) -> GateScreen | None:
    if isinstance(row, MoveRow) and isinstance(row.body, GatePassedMove):
        return row.body.screen
    return None


def _screen_fault(screen: GateScreen) -> str | None:
    values = (
        [screen.values] if screen.test is None else [screen.values, screen.test.values]
    )
    if not all(is_hash(v.weights_sha256) and is_hash(v.adapter_sha256) for v in values):
        return "a screen's base or adapter hash of the wrong form"
    if not all(
        v.yes_token_id >= 0 and 0 <= v.threshold_ppm <= MOST_SCORE_PPM for v in values
    ):
        return "a screen's token id or threshold out of range"
    if screen.test is not None and not is_id(screen.test.row_id):
        return "a screen test's row id of the wrong form"
    counts = screen.counts
    if min(counts.hit, counts.clear, counts.unclear, counts.unscreened) < 0:
        return "a screen count under 0"
    return None


def _report_fault(body: ReportBody) -> str | None:
    if not is_hash(body.candidate) or not is_hash(body.rule_hash):
        return "a report's candidate or rule hash of the wrong form"
    if body.within_limits != (body.why is None):
        return "a report with a why exactly when it is not within limits"
    if not all(is_id(run) for run in body.runs):
        return "a report's session id of the wrong form"
    if body.stage == "shadow" and (body.wait or body.streak_needed != 0):
        return "a shadow report with a wait"
    if body.streak_needed < 0 or (body.wait and not body.within_limits):
        return "a share report with a wait it cannot have"
    return None


def _notice_fault(row: NoticeRow) -> str | None:
    body = row.body
    if not is_hash(body.candidate) or not is_id(body.report):
        return "a notice's candidate or report of the wrong form"
    if not is_time_text(body.promote_after):
        return "a notice's time of the wrong form"
    return None


def _approval_fault(approval: Approval) -> str | None:
    if (approval.kind == "rule") != (approval.rule is not None):
        return "a rule named exactly when a rule approved"
    if approval.rule is not None and _RULE.fullmatch(approval.rule) is None:
        return f"the rule name {approval.rule[:64]!r}"
    return None


def _proposer_fault(proposer: Proposer) -> str | None:
    counts = (proposer.input_tokens, proposer.output_tokens, proposer.micro_dollars)
    if min(counts) < 0:
        return "a proposer's count under 0"
    if proposer.kind != "model":
        # Your change calls no model. The agent's skill is written in a run
        # of its own, whose events hold the model and the cost, so the row
        # names neither: they are the run's, not the loop's.
        no_call = proposer.model is None and counts == (0, 0, 0)
        return None if no_call else f"a change by {proposer.kind} with a model call"
    if proposer.model is None or not 1 <= len(proposer.model) <= _MOST_MODEL:
        return "a proposer's model of the wrong form"
    return None


def _target_fault(surface: Surface, target: str) -> str | None:
    if surface == "skill":
        found = _NAME.fullmatch(target) is not None
    elif surface == "instructions":
        found = target == _INSTRUCTIONS
    else:
        found = _TOOL_OR_TABLE.fullmatch(target) is not None
    return None if found else f"the {surface} target {target[:64]!r}"


def _type_fault(failure_type: str) -> str | None:
    if _NAME.fullmatch(failure_type) is None:
        return f"the failure type {failure_type[:64]!r}"
    return None


def _cases_fault(cases: tuple[str, ...]) -> str | None:
    if not all(_CASE_ID.fullmatch(case) for case in cases):
        return "a case id of the wrong form"
    if len(set(cases)) != len(cases):
        return "a case named twice"
    return None


def _text_fault(field: str, text: str) -> str | None:
    if len(text) > MOST_REASON:
        return f"a {field} of {len(text)} characters, over the most of {MOST_REASON}"
    return None
