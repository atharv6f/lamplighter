"""The loop's candidates: `candidate.list`, `candidate.get`, and the ones ready for you.

Each is read from the loop as `improvement.get` reads it (see
`improvement.py`), so they share the `improvement` mark.

What a handler expects to fail, and what each becomes:
- A part of the loop does not read: `bad_request`, as in `improvement.py`.
- `candidate.get` names no candidate: `no_such`.
- The rollout's rows, the stored configs or the event log cannot be read:
  the service's own stores failed, a fault.
"""

from collections.abc import Mapping, Sequence

from lamplighter.app.candidate_records import (
    Evidence,
    candidate_evidence,
    candidate_record,
    changed_texts,
    proposer_source,
    with_wanted,
)
from lamplighter.app.config_files import config_files
from lamplighter.app.link.context import AttentionSource, LinkContext, ReadHandler
from lamplighter.app.link.improvement import LoopNow, improvement_mark, loop_now
from lamplighter.app.link.wire_improvement import ImprovementParts
from lamplighter.core import wanted_actions
from lamplighter.core.link import marked
from lamplighter.ports import (
    CandidateRow,
    EventLog,
    Failure,
    ReportRow,
    RolloutState,
    rollout_state,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    AttentionEntry,
    Candidate,
    CandidateGetParams,
    CandidateGetReturns,
    CandidateListParams,
    CandidateListReturns,
    CandidateStage,
)

# The order of the list: the one in rollout, the suggested, the ones put in
# use, then the ones that ended, which are listed only when asked for.
_GROUPS: tuple[tuple[CandidateStage, ...], ...] = (
    ("gate_passed", "shadow", "share"),
    ("suggested",),
    ("promoted",),
    ("withdrawn", "reverted"),
)
_ENDED: tuple[CandidateStage, ...] = ("withdrawn", "reverted")
_NO_SUCH = "No candidate has that id."


async def candidate_list(
    context: LinkContext, params: CandidateListParams
) -> CandidateListReturns | Refusal | Failure:
    """Give the candidates, in the list's order, each group newest first."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    now = await loop_now(context.own.get(ImprovementParts))
    if not isinstance(now, LoopNow):
        return now
    found = _records(now)
    shown = [one for one in found if params.ended or one.stage not in _ENDED]
    return CandidateListReturns(
        candidates=_in_order(shown), rev=improvement_mark(now), at_pos=at_pos
    )


async def candidate_get(
    context: LinkContext, params: CandidateGetParams
) -> CandidateGetReturns | Refusal | Failure:
    """Give one candidate with its whole change, the gate, its reports and moves."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    now = await loop_now(context.own.get(ImprovementParts))
    if not isinstance(now, LoopNow):
        return now
    found = _row_of(now, params.candidate)
    if found is None:
        return refusal("no_such", _NO_SUCH)
    configs = now.read.configs
    parent = await configs.get(found.body.parent)
    if isinstance(parent, Failure):
        return parent
    changed = await configs.get(found.body.candidate)
    if isinstance(changed, Failure):
        return changed
    evidence = candidate_evidence(now.rows, now.ledger, found.body.candidate)
    wanted = await _wanted_counts(context.log, evidence)
    if isinstance(wanted, Failure):
        return wanted
    shown = with_wanted(evidence, wanted)
    before, after = changed_texts(
        config_files(parent), config_files(changed), proposer_source(found)
    )
    return CandidateGetReturns(
        candidate=candidate_record(now.rows, rollout_state(now.rows), found, evidence),
        before=before,
        after=after,
        gate=shown.gate,
        reports=shown.reports,
        moves=shown.moves,
        at_pos=at_pos,
    )


async def candidates_ready(
    context: LinkContext,
) -> tuple[AttentionEntry, ...] | Failure:
    """Give an entry for the candidate whose trial is done and that waits for your yes.

    That is the one in share whose share report is in and within limits.
    With no loop wired, or one that does not read, there is none: the
    improvement page says why the loop does not read.
    """
    parts = context.own.find(ImprovementParts)
    if parts is None:
        return ()
    now = await loop_now(parts)
    if isinstance(now, Refusal):
        return ()
    if isinstance(now, Failure):
        return now
    rollout = rollout_state(now.rows).rollout
    report = None if rollout is None else rollout.share_report
    if rollout is None or report is None or not report.body.within_limits:
        return ()
    found = _row_of(now, rollout.candidate)
    assert found is not None, rollout.candidate
    return (_ready_entry(found, report),)


def _records(now: LoopNow) -> list[Candidate]:
    # Every candidate as a record, oldest first. The list's marks leave out
    # the counts of wanted actions, so no session log is read here.
    state = rollout_state(now.rows)
    return [
        _record(now, state, row) for row in now.rows if isinstance(row, CandidateRow)
    ]


def _record(now: LoopNow, state: RolloutState, row: CandidateRow) -> Candidate:
    evidence = candidate_evidence(now.rows, now.ledger, row.body.candidate)
    return candidate_record(now.rows, state, row, evidence)


def _in_order(found: Sequence[Candidate]) -> tuple[Candidate, ...]:
    # Each group in turn, and in a group the one whose stage moved last
    # first. Rows are written in time order, so a stable sort on the time
    # keeps a later candidate first when two moved at the same moment.
    ordered: list[Candidate] = []
    for group in _GROUPS:
        members = [one for one in reversed(found) if one.stage in group]
        ordered.extend(sorted(members, key=lambda one: one.stage_since, reverse=True))
    return tuple(ordered)


def _row_of(now: LoopNow, candidate: str) -> CandidateRow | None:
    return next(
        (
            row
            for row in now.rows
            if isinstance(row, CandidateRow) and row.body.candidate == candidate
        ),
        None,
    )


async def _wanted_counts(log: EventLog, evidence: Evidence) -> list[int] | Failure:
    # For each shadow report, the actions its rehearsals wanted and did not
    # get. Each rehearsal's session comes before its real run's, so only the
    # even places name rehearsals. A session no longer in the log counts
    # none, as what it wanted is not known.
    counts: list[int] = []
    for report in evidence.reports:
        if report.stage != "shadow":
            counts.append(0)
            continue
        count = 0
        for session in report.runs[::2]:
            events = await log.read(session, 0)
            if isinstance(events, Failure):
                return events
            count += len(wanted_actions(events))
        counts.append(count)
    return counts


def _ready_entry(found: CandidateRow, report: ReportRow) -> AttentionEntry:
    body = found.body
    surface = body.surface.replace("_", " ")
    line = (
        f"The change to the {surface} {body.target} has finished its trial"
        " and waits for your yes."
    )
    return AttentionEntry(
        id=f"candidate_ready:{body.candidate}",
        kind="candidate_ready",
        since=report.at,
        line=marked(line, "harness"),
        candidate=body.candidate,
    )


READS: Mapping[str, ReadHandler] = {
    "candidate.list": candidate_list,
    "candidate.get": candidate_get,
}

ATTENTION: tuple[AttentionSource, ...] = (candidates_ready,)
