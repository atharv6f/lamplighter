"""Made-up rows of the rollout ledger, and a whole made-up rollout built from them."""

import asyncio
import itertools
import json
import os
from multiprocessing.queues import Queue
from multiprocessing.synchronize import Barrier
from pathlib import Path

from lamplighter.ports import (
    Approval,
    CandidateBody,
    CandidateRow,
    GateOutcome,
    GatePassedMove,
    GateSide,
    MoveBody,
    MoveRow,
    NoticeBody,
    NoticeRow,
    OverrideBody,
    OverrideRow,
    PromotedMove,
    ProposalRefusedBody,
    ProposalRefusedRow,
    Proposer,
    ReportBody,
    ReportRow,
    ReportStage,
    ReportWhy,
    RevertedMove,
    RolloutRow,
    RowAuthor,
    ShadowMove,
    ShareMove,
    SourceBody,
    SourceRow,
    SplitName,
    Surface,
    TagBody,
    TagRow,
    WithdrawnMove,
    WithdrawWhy,
    read_rollout_row,
    rollout_row_text,
)

# Made-up config ids, each 64 hex characters.
FIRST = "a" * 64
SECOND = "b" * 64
THIRD = "c" * 64
FOURTH = "d" * 64
RULE_HASH = "e" * 64
REVISION = "1" * 40
OTHER_REVISION = "2" * 40
CASE = "0123456789abcdef"
AT = "2026-11-29T10:00:00.000Z"
LATER = "2026-12-01T10:00:00.000Z"
_IDS = itertools.count(1)
BY_HAND = Proposer(
    kind="you", model=None, input_tokens=0, output_tokens=0, micro_dollars=0
)
BY_MODEL = Proposer(
    kind="model",
    model="made-up-model",
    input_tokens=1_000,
    output_tokens=200,
    micro_dollars=9_000,
)
YOU = Approval(kind="you", rule=None)


def new_id() -> str:
    return f"row-{os.getpid()}-{next(_IDS)}"


def by_rule(rule: str) -> Approval:
    return Approval(kind="rule", rule=rule)


def override(
    config: str,
    previous: str | None,
    candidate: str | None = None,
    approved_by: Approval = YOU,
    by: RowAuthor = "you",
) -> OverrideRow:
    return OverrideRow(
        kind="override",
        row_id=new_id(),
        at=AT,
        by=by,
        code_revision=REVISION,
        body=OverrideBody(
            config=config,
            previous=previous,
            candidate=candidate,
            reason="Made-up reason.",
            unmeasured=False,
            approved_by=approved_by,
        ),
    )


def candidate(
    config: str,
    parent: str,
    surface: Surface = "skill",
    target: str = "read-first",
    from_outside: bool = False,
    by: RowAuthor = "command",
) -> CandidateRow:
    return CandidateRow(
        kind="candidate",
        row_id=new_id(),
        at=AT,
        by=by,
        code_revision=REVISION,
        body=CandidateBody(
            candidate=config,
            parent=parent,
            surface=surface,
            target=target,
            replaces_sha256=None,
            failure_type="read-before-write",
            cases=(CASE,),
            proposer=BY_MODEL,
            reason="Made-up reason.",
            from_outside=from_outside,
            unmeasured=False,
            check_note=None,
        ),
    )


def gate_side(
    split: SplitName,
    outcome: GateOutcome,
    config_ids: tuple[str, ...],
    revision: str = REVISION,
) -> GateSide:
    return GateSide(
        row_id=new_id(),
        experiment=f"made-up-{split.replace('_', '-')}",
        outcome=outcome,
        config_ids=config_ids,
        split=split,
        code_revision=revision,
        rule_hash=RULE_HASH,
        guard_down=0,
    )


def gate_passed(
    config: str, active: str, revision: str = REVISION, by: RowAuthor = "command"
) -> MoveRow:
    ids = (active, config)
    return move(
        GatePassedMove(
            stage="gate_passed",
            candidate=config,
            approved_by=by_rule("gate") if by == "service" else YOU,
            dev=gate_side("dev", "keep", ids, revision),
            held_out=gate_side("held_out", "keep", ids, revision),
            guard_margin=2,
        ),
        by=by,
        revision=revision,
    )


def move(
    body: MoveBody, by: RowAuthor = "service", revision: str = REVISION, at: str = AT
) -> MoveRow:
    return MoveRow(
        kind="move",
        row_id=new_id(),
        at=at,
        by=by,
        code_revision=revision,
        body=body,
    )


def shadow(config: str, revision: str = REVISION) -> MoveRow:
    body = ShadowMove(
        stage="shadow", candidate=config, approved_by=by_rule("gate_passed")
    )
    return move(body, revision=revision)


def share(config: str, report: str, revision: str = REVISION) -> MoveRow:
    body = ShareMove(
        stage="share",
        candidate=config,
        approved_by=by_rule("shadow_report"),
        report=report,
        share_permille=200,
    )
    return move(body, revision=revision)


def promoted(
    config: str,
    report: str,
    approved_by: Approval = YOU,
    revision: str = REVISION,
    at: str = AT,
) -> MoveRow:
    by: RowAuthor = "you" if approved_by.kind == "you" else "service"
    body = PromotedMove(
        stage="promoted", candidate=config, approved_by=approved_by, report=report
    )
    return move(body, by=by, revision=revision, at=at)


def withdrawn(config: str, why: WithdrawWhy = "you") -> MoveRow:
    by: RowAuthor = "you" if why == "you" else "service"
    approval = YOU if why == "you" else by_rule(why)
    body = WithdrawnMove(
        stage="withdrawn", candidate=config, approved_by=approval, why=why
    )
    return move(body, by=by)


def reverted(to: str, leaves: str) -> MoveRow:
    body = RevertedMove(
        stage="reverted", candidate=None, approved_by=YOU, to=to, leaves=leaves
    )
    return move(body, by="you")


def report(
    config: str,
    stage: ReportStage,
    why: ReportWhy | None = None,
    wait: bool = False,
    streak_needed: int = 0,
) -> ReportRow:
    return ReportRow(
        kind="report",
        row_id=new_id(),
        at=AT,
        by="service",
        code_revision=REVISION,
        body=ReportBody(
            candidate=config,
            stage=stage,
            rule_hash=RULE_HASH,
            within_limits=why is None,
            why=why,
            runs=("session-1",),
            numbers={"pairs": 5},
            wait=wait,
            streak_needed=streak_needed,
        ),
    )


def notice(config: str, report: str, promote_after: str = AT) -> NoticeRow:
    return NoticeRow(
        kind="notice",
        row_id=new_id(),
        at=AT,
        by="service",
        code_revision=REVISION,
        body=NoticeBody(candidate=config, report=report, promote_after=promote_after),
    )


def tag(case: str | None = CASE, of: str | None = None) -> TagRow:
    return TagRow(
        kind="tag",
        row_id=new_id(),
        at=AT,
        by="you",
        code_revision=REVISION,
        body=TagBody(case=case, candidate=of, failure_type="read-before-write"),
    )


def source() -> SourceRow:
    return SourceRow(
        kind="source",
        row_id=new_id(),
        at=AT,
        by="you",
        code_revision=REVISION,
        body=SourceBody(task="made-up-task", cases=(CASE,)),
    )


def proposal_refused() -> ProposalRefusedRow:
    return ProposalRefusedRow(
        kind="proposal_refused",
        row_id=new_id(),
        at=AT,
        by="command",
        code_revision=REVISION,
        body=ProposalRefusedBody(
            failure_type="read-before-write",
            surface="skill",
            target="read-first",
            cases=(CASE,),
            proposer=BY_MODEL,
            why="The reply called no tool.",
        ),
    )


def in_share(config: str = SECOND, active: str = FIRST) -> list[RolloutRow]:
    """Give the rows from the first override to a candidate in share."""
    gate = gate_passed(config, active)
    shadow_report = report(config, "shadow")
    return [
        override(active, None),
        candidate(config, active),
        gate,
        shadow(config),
        shadow_report,
        share(config, shadow_report.row_id),
    ]


def whole_rollout(config: str = SECOND, active: str = FIRST) -> list[RolloutRow]:
    """Give the rows of one candidate from the first override to its promotion."""
    rows = in_share(config, active)
    share_report = report(config, "share")
    return [*rows, share_report, promoted(config, share_report.row_id)]


def append_each(
    rows_file: str, path: str, barrier: "Barrier", answers: "Queue[list[str]]"
) -> None:
    """In a second process: append each row of the file, at once with the others."""
    from lamplighter.adapters import FileRolloutLedger

    texts = json.loads(Path(rows_file).read_text(encoding="utf-8"))
    ledger = FileRolloutLedger(Path(path))
    barrier.wait()
    found: list[str] = []
    for text in texts:
        answer = asyncio.run(ledger.append(read_rollout_row(text)))
        found.append("added" if answer is None else answer.kind)
    answers.put(found)


def append_forever(path: str) -> None:
    """In a second process: append tags with ids of its own until killed."""
    from lamplighter.adapters import FileRolloutLedger

    ledger = FileRolloutLedger(Path(path))
    for number in itertools.count():
        row = TagRow(
            kind="tag",
            row_id=f"k{os.getpid()}-{number}",
            at=AT,
            by="you",
            code_revision=REVISION,
            body=TagBody(case=CASE, candidate=None, failure_type="made-up"),
        )
        asyncio.run(ledger.append(row))


def texts(rows: list[RolloutRow]) -> list[str]:
    """Give each row as its saved line."""
    return [rollout_row_text(row) for row in rows]
