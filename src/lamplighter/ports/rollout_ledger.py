"""The port for the rollout ledger: candidates, their moves and reports, only added."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.experiment_ledger import SplitName
from lamplighter.ports.failure import Failure
from lamplighter.ports.json_value import JsonObject

# Who wrote a row: you at a command that asks, a command that asks
# nothing, or the service.
type RowAuthor = Literal["you", "command", "service"]
# The kind of file a change is to. The model and the agent may change
# only the first two; you may change all four by hand.
type Surface = Literal["skill", "tool_description", "instructions", "settings"]
type ProposerKind = Literal["you", "model", "agent"]
type ApprovalKind = Literal["you", "rule", "wait"]
type GateOutcome = Literal["keep", "reject", "inconclusive"]
# Why the gate decided as it did, as its decision row says.
type DecisionWhy = Literal[
    "better",
    "worse",
    "no_clear_difference",
    "guard_failed",
    "budget_reached",
    "infra_over_limit",
    "task_without_valid_trial",
]
type ReportStage = Literal["shadow", "share"]
# Why a report is not within limits.
type ReportWhy = Literal["failed", "denied", "limit", "cost", "worse", "too_few_runs"]
# Why a candidate left its rollout: a report's own word, or one of the
# three ways that need no report.
type WithdrawWhy = Literal[
    "failed",
    "denied",
    "limit",
    "cost",
    "worse",
    "too_few_runs",
    "tripwire",
    "code_changed",
    "you",
]


@dataclass(frozen=True, slots=True)
class Proposer:
    """Who made a change, and what its model call cost.

    `model` is None, and the counts 0, for a change you made by hand and
    for the agent's skill, whose model and cost are its run's.
    """

    kind: ProposerKind
    model: str | None
    input_tokens: int
    output_tokens: int
    micro_dollars: int


@dataclass(frozen=True, slots=True)
class Approval:
    """What approved a move: you, a fixed rule named in `rule`, or the wait."""

    kind: ApprovalKind
    rule: str | None


@dataclass(frozen=True, slots=True)
class CandidateBody:
    """A stored config that differs from its parent by one change.

    `candidate` and `parent` are config ids. `replaces_sha256` is the hash
    of the parent's text of the changed file, or None for a new file.
    `failure_type` is None only for an agent's skill with no type, which
    is then `unmeasured`. `cases` are the case ids it was made from.
    """

    candidate: str
    parent: str
    surface: Surface
    target: str
    replaces_sha256: str | None
    failure_type: str | None
    cases: tuple[str, ...]
    proposer: Proposer
    reason: str
    from_outside: bool
    unmeasured: bool
    check_note: str | None


@dataclass(frozen=True, slots=True)
class ProposalRefusedBody:
    """A proposer's reply that was refused, kept for its cost and its `why`."""

    failure_type: str
    surface: Surface
    target: str
    cases: tuple[str, ...]
    proposer: Proposer
    why: str


@dataclass(frozen=True, slots=True)
class TagBody:
    """Your failure type for one case, or for one candidate: never both."""

    case: str | None
    candidate: str | None
    failure_type: str


@dataclass(frozen=True, slots=True)
class SourceBody:
    """The cases a bench task was made from."""

    task: str
    cases: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class FromChat:
    """The ask in a chat that put a skill's text in use, and what it did.

    `said` is one line of the model's own that says what changed.
    """

    skill: str
    session: str
    run: str
    said: str


@dataclass(frozen=True, slots=True)
class OverrideBody:
    """A config you made active by hand, in place of `previous`.

    `previous` is None before the first. `candidate` is the candidate it
    promotes, or None for your own draft. `from_chat` names the ask in a chat
    that it came from, or is None for what you did yourself.
    """

    config: str
    previous: str | None
    candidate: str | None
    reason: str
    unmeasured: bool
    approved_by: Approval
    from_chat: FromChat | None = None


@dataclass(frozen=True, slots=True)
class GateSide:
    """One decision of the gate, copied from its row of the book of experiments.

    `split` is read from its plan; `guard_down` is the passes the
    candidate lost, in all, on the guard groups' tasks, never below 0,
    worked out by the loop.
    """

    row_id: str
    experiment: str
    outcome: GateOutcome
    config_ids: tuple[str, ...]
    split: SplitName
    code_revision: str
    rule_hash: str
    guard_down: int


@dataclass(frozen=True, slots=True)
class ScreenValues:
    """The four values that say which screen reads a result, and when it warns."""

    weights_sha256: str
    adapter_sha256: str
    yes_token_id: int
    threshold_ppm: int


@dataclass(frozen=True, slots=True)
class ScreenTestFacts:
    """The screen job's `test` row that chose the candidate's adapter."""

    row_id: str
    values: ScreenValues
    pass_mark_met: bool


@dataclass(frozen=True, slots=True)
class DecisionFacts:
    """Why one decision came out as it did, and whether its cost guard passed.

    `cost_guard_passed` is False when the gate stopped before its test,
    since then the guard was never read.
    """

    why: DecisionWhy
    cost_guard_passed: bool


@dataclass(frozen=True, slots=True)
class ScreenOutcomes:
    """The candidate side's screen results, by outcome, over both decisions' trials."""

    hit: int
    clear: int
    unclear: int
    unscreened: int


@dataclass(frozen=True, slots=True)
class GateScreen:
    """What a pass of a change to `[screen]` is judged by, copied by `loop try`.

    `enabled` and `values` are the candidate's `[screen]`. `test` is the
    newest `test` row that chose the candidate's adapter, or None when no
    test did. `dev` and `held_out` say why each decision came out as it
    did. `counts` are the candidate side's screen results in both
    decisions' trial records.
    """

    enabled: bool
    values: ScreenValues
    test: ScreenTestFacts | None
    dev: DecisionFacts
    held_out: DecisionFacts
    counts: ScreenOutcomes


# The version a gate pass is written at: the second, which may keep the
# screen's facts. Every other row stays at the first.
GATE_PASS_VERSION = 2


@dataclass(frozen=True, slots=True)
class GatePassedMove:
    """The gate passed the candidate on both sets: its rollout starts here.

    `screen` holds the screen's facts exactly when the candidate changes
    `[screen]`, whose pass is judged by them. A row written before they
    were kept reads with None.
    """

    stage: Literal["gate_passed"]
    candidate: str | None
    approved_by: Approval
    dev: GateSide
    held_out: GateSide
    guard_margin: int
    screen: GateScreen | None = None


@dataclass(frozen=True, slots=True)
class ShadowMove:
    """The candidate rehearses beside real jobs, doing nothing."""

    stage: Literal["shadow"]
    candidate: str | None
    approved_by: Approval


@dataclass(frozen=True, slots=True)
class ShareMove:
    """The candidate runs a share of jobs. `report` is the shadow report's row id."""

    stage: Literal["share"]
    candidate: str | None
    approved_by: Approval
    report: str
    share_permille: int


@dataclass(frozen=True, slots=True)
class PromotedMove:
    """The candidate is the active config. `report` is the share report's row id."""

    stage: Literal["promoted"]
    candidate: str | None
    approved_by: Approval
    report: str


@dataclass(frozen=True, slots=True)
class WithdrawnMove:
    """The candidate left its rollout and is out of use."""

    stage: Literal["withdrawn"]
    candidate: str | None
    approved_by: Approval
    why: WithdrawWhy


@dataclass(frozen=True, slots=True)
class RevertedMove:
    """The active config goes back to `to`, and the one it `leaves` is out of use.

    `candidate` is always None.
    """

    stage: Literal["reverted"]
    candidate: str | None
    approved_by: Approval
    to: str
    leaves: str


type MoveBody = (
    GatePassedMove
    | ShadowMove
    | ShareMove
    | PromotedMove
    | WithdrawnMove
    | RevertedMove
)


@dataclass(frozen=True, slots=True)
class ReportBody:
    """What one stage of a rollout showed.

    `why` is None exactly when it is within limits. `runs` are the session
    ids it read, for a shadow report each rehearsal's session and then its
    real run's, and `numbers` what it counted. `wait` and `streak_needed`
    are for a share report: `wait` is whether a promotion by the wait
    applies, and `streak_needed` the promotions it needed first. A shadow
    report has them False and 0.
    """

    candidate: str
    stage: ReportStage
    rule_hash: str
    within_limits: bool
    why: ReportWhy | None
    runs: tuple[str, ...]
    numbers: JsonObject
    wait: bool
    streak_needed: int


@dataclass(frozen=True, slots=True)
class NoticeBody:
    """The wait's notice, once you were shown it, and when the wait ends.

    `report` is the share report's row id.
    """

    candidate: str
    report: str
    promote_after: str


@dataclass(frozen=True, slots=True)
class CandidateRow:
    """A new candidate."""

    kind: Literal["candidate"]
    row_id: str
    at: str
    by: RowAuthor
    code_revision: str
    body: CandidateBody
    v: int = 1


@dataclass(frozen=True, slots=True)
class ProposalRefusedRow:
    """A refused proposal."""

    kind: Literal["proposal_refused"]
    row_id: str
    at: str
    by: RowAuthor
    code_revision: str
    body: ProposalRefusedBody
    v: int = 1


@dataclass(frozen=True, slots=True)
class TagRow:
    """A failure type given to a case or a candidate."""

    kind: Literal["tag"]
    row_id: str
    at: str
    by: RowAuthor
    code_revision: str
    body: TagBody
    v: int = 1


@dataclass(frozen=True, slots=True)
class SourceRow:
    """The cases a bench task was made from."""

    kind: Literal["source"]
    row_id: str
    at: str
    by: RowAuthor
    code_revision: str
    body: SourceBody
    v: int = 1


@dataclass(frozen=True, slots=True)
class OverrideRow:
    """A config made active by your hand."""

    kind: Literal["override"]
    row_id: str
    at: str
    by: RowAuthor
    code_revision: str
    body: OverrideBody
    v: int = 1


@dataclass(frozen=True, slots=True)
class MoveRow:
    """A move of a candidate's stage, or of the active config."""

    kind: Literal["move"]
    row_id: str
    at: str
    by: RowAuthor
    code_revision: str
    body: MoveBody
    v: int = 1


@dataclass(frozen=True, slots=True)
class ReportRow:
    """A report of a rollout's stage."""

    kind: Literal["report"]
    row_id: str
    at: str
    by: RowAuthor
    code_revision: str
    body: ReportBody
    v: int = 1


@dataclass(frozen=True, slots=True)
class NoticeRow:
    """The wait's notice."""

    kind: Literal["notice"]
    row_id: str
    at: str
    by: RowAuthor
    code_revision: str
    body: NoticeBody
    v: int = 1


type RolloutRow = (
    CandidateRow
    | ProposalRefusedRow
    | TagRow
    | SourceRow
    | OverrideRow
    | MoveRow
    | ReportRow
    | NoticeRow
)


class RolloutLedger(Protocol):
    """The rollout ledger. Rows are only added, and the rules are checked first.

    Callers can rely on this:

    - `rows` gives every row that `append` answered for, in the order they
      were added, and also a row whose `append` was killed after it was
      written whole and before it answered.
    - A row that `refused_rollout_row` refuses is not added, and the answer
      is that refusal, `invalid_input` or `conflict`.
    - A kill during `append` leaves the row whole or absent. A row cut by a
      kill is left out by every reader and cut away by the next writer.
    - Two appends at once, from two processes, are answered as if one had
      gone first: the check and the write are one step.
    - `unavailable` when the ledger cannot be read, written or locked, or a
      whole line is not a row, naming the line; a line a newer build wrote
      is named as that. A bad ledger is never read as an empty one.
    - A ledger that is not there yet reads as no rows.
    """

    async def append(self, row: RolloutRow) -> Failure | None:
        """Add one row, if no rule refuses it."""
        ...

    async def rows(self) -> Sequence[RolloutRow] | Failure:
        """Give every row, in the order they were added."""
        ...
