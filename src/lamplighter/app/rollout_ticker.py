"""The rollout at each tick: a candidate past the gate rehearses beside your jobs.

The service moves a candidate that passed the gate into shadow, takes off
one whose gate ran on other code, and puts a rehearsal of each job it
starts while the shadow needs one. Once enough rehearsals have ended, or
the stage has run out of days, it writes the shadow report and makes the
move the report calls for. In share, the share stage takes its own step.
The rows say everything: a kill at any point
leaves rows the next tick reads and carries on from.
"""

import logging
from datetime import timedelta

from lamplighter.app.rollout_notices import (
    code_changed_notice,
    rollout_told,
    shadow_notice,
    share_notice,
    withdrawn_notice,
)
from lamplighter.app.rollout_parts import (
    RolloutParts,
    append_move,
    append_report,
    ran_out,
)
from lamplighter.app.share_stage import share_step
from lamplighter.core import (
    Rehearsal,
    RolloutRule,
    StageVerdict,
    rehearsal_of,
    rollout_rule_hash,
    shadow_inbound,
    shadow_ran_out,
    shadow_report,
    shadow_room,
)
from lamplighter.ports import (
    SHADOW_CHANNEL,
    Approval,
    CameBefore,
    Failure,
    OccurrenceRow,
    ReportBody,
    ReportRow,
    Rollout,
    ShadowMove,
    ShareMove,
    WithdrawnMove,
    rollout_state,
    shadow_session_id,
    utc_text,
)

_log = logging.getLogger(__name__)


class RolloutTicker:
    """Moves the candidate in rollout at each tick, and rehearses jobs in shadow.

    Callers can rely on this:

    - A candidate whose `gate_passed` is at another code revision than the
      service's is withdrawn, `code_changed`, and you are told.
    - A candidate at `gate_passed` moves to `shadow`, approved by the rule
      `gate_passed`, and you are told.
    - In shadow, the shadow report is appended once the rule's count of
      counted rehearsals have ended with their real runs, or, failing
      that, once `stage_max_days` have passed since the shadow move, as
      too few runs.
    - A shadow report within limits moves the candidate to `share`, and
      one not within limits withdraws it with the report's `why`, each
      approved by the rule `shadow_report`, and you are told. A kill
      between the report and its move leaves the report, and the next
      tick makes the move.
    - In share, `share_step` takes the stage's step.
    - Each row is told once at most: a kill between a row and its notice
      loses the notice. The wait's notice is the one sent before its row:
      it is sent again at each tick until Telegram takes it, so it may
      come more than once.
    - A row the ledger refuses is logged, and the tick goes on. A failure
      of a store is returned.
    - With no rule read, nothing moves and nothing is rehearsed.
    """

    def __init__(self, parts: RolloutParts) -> None:
        """Read and write through `parts`; say once if the rule cannot be read."""
        self._parts = parts
        if isinstance(parts.rule, Failure):
            _log.warning(
                "The rollout's rule could not be read, so no candidate moves: %s",
                parts.rule.message,
            )

    async def tick(self) -> Failure | None:
        """Move the candidate in rollout one step, if one is due."""
        rule = self._parts.rule
        if isinstance(rule, Failure):
            return None
        rows = await self._parts.rollout.rows()
        if isinstance(rows, Failure):
            return rows
        state = rollout_state(rows)
        rollout = state.rollout
        if rollout is None:
            return None
        if not self._same_code(rollout):
            withdrawn = WithdrawnMove(
                stage="withdrawn",
                candidate=rollout.candidate,
                approved_by=Approval(kind="rule", rule="code_changed"),
                why="code_changed",
            )
            text = code_changed_notice(rollout.candidate, self._parts.instance)
            notice = rollout_told(rollout.candidate, "withdrawn", text, needs_you=False)
            return await append_move(self._parts, withdrawn, notice)
        if rollout.stage == "gate_passed":
            shadow = ShadowMove(
                stage="shadow",
                candidate=rollout.candidate,
                approved_by=Approval(kind="rule", rule="gate_passed"),
            )
            text = shadow_notice(rollout.candidate)
            notice = rollout_told(rollout.candidate, "shadow", text, needs_you=False)
            return await append_move(self._parts, shadow, notice)
        if rollout.stage == "share":
            return await share_step(self._parts, rows, rollout, state.streak, rule)
        if rollout.stage != "shadow":
            return None
        if rollout.shadow_report is not None:
            return await self._after_shadow(rollout, rollout.shadow_report, rule)
        return await self._shadow_report(rollout, rule)

    async def rehearse(
        self, row: OccurrenceRow, before: CameBefore | None = None
    ) -> Failure | None:
        """Put the rehearsal of a job's occurrence, when the shadow has room for it.

        Called as the occurrence's run starts, before its brief is put, so
        a kill between the two puts the rehearsal again with the brief,
        and the inbox keeps it once. Only an occurrence due since the
        shadow began is rehearsed, and only while the counted and open
        rehearsals are fewer than the rule's. One of a job kept on this Mac is
        kept here too, as its brief says so. `before` is what the job's own run
        is told of the past.
        """
        rule = self._parts.rule
        if isinstance(rule, Failure):
            return None
        rows = await self._parts.rollout.rows()
        if isinstance(rows, Failure):
            return rows
        rollout = rollout_state(rows).rollout
        if (
            rollout is None
            or rollout.stage != "shadow"
            or not self._same_code(rollout)
            or row.due_at < rollout.stage_since
        ):
            return None
        # Put again after a kill, the inbox keeps the first copy, and room
        # already counts it.
        rehearsals = await self._rehearsals(rollout)
        if isinstance(rehearsals, Failure):
            return rehearsals
        if shadow_room(rehearsals, rule) == 0:
            return None
        accepted = await self._parts.inbox.accept(
            shadow_inbound(row, rollout.candidate, before)
        )
        return accepted if isinstance(accepted, Failure) else None

    def _same_code(self, rollout: Rollout) -> bool:
        # The gate measured the candidate on its own code revision.
        return rollout.gate_passed.code_revision == self._parts.code_revision

    async def _shadow_report(
        self, rollout: Rollout, rule: RolloutRule
    ) -> Failure | None:
        # Appends the report when it is due, then the move it calls for.
        rehearsals = await self._rehearsals(rollout)
        if isinstance(rehearsals, Failure):
            return rehearsals
        verdict = shadow_report(rehearsals, rule)
        if verdict is None and ran_out(self._parts.clock, rollout, rule):
            verdict = shadow_ran_out(rehearsals)
        if verdict is None:
            return None
        report = await append_report(self._parts, _report_body(rollout, verdict, rule))
        if report is None or isinstance(report, Failure):
            return report
        return await self._after_shadow(rollout, report, rule)

    async def _after_shadow(
        self, rollout: Rollout, report: ReportRow, rule: RolloutRule
    ) -> Failure | None:
        # The move a shadow report calls for, as the stage is still shadow.
        approved = Approval(kind="rule", rule="shadow_report")
        why = report.body.why
        if why is not None:
            withdrawn = WithdrawnMove(
                stage="withdrawn",
                candidate=rollout.candidate,
                approved_by=approved,
                why=why,
            )
            text = withdrawn_notice(rollout.candidate, why, "shadow", rule)
            notice = rollout_told(rollout.candidate, "withdrawn", text, needs_you=False)
            return await append_move(self._parts, withdrawn, notice)
        share = ShareMove(
            stage="share",
            candidate=rollout.candidate,
            approved_by=approved,
            report=report.row_id,
            share_permille=rule.share_permille,
        )
        text = share_notice(rollout.candidate, rule.share_permille)
        notice = rollout_told(rollout.candidate, "share", text, needs_you=False)
        return await append_move(self._parts, share, notice)

    async def _rehearsal_put(
        self, rollout: Rollout, row: OccurrenceRow
    ) -> bool | Failure:
        # Whether this candidate's rehearsal of the occurrence is in the inbox.
        found = await self._parts.inbox.session_of(SHADOW_CHANNEL, row.key)
        if isinstance(found, Failure):
            return found
        return found == shadow_session_id(rollout.candidate, row.key)

    async def _rehearsals(self, rollout: Rollout) -> list[Rehearsal] | Failure:
        # Each rehearsal put in this shadow, oldest occurrence first.
        parts = self._parts
        # A row is claimed once due, so every claimed row is due by now.
        # The end is a day on so a row due at this very tick is in.
        until = utc_text(parts.clock.now() + timedelta(days=1))
        rows = await parts.jobs.due_between(rollout.stage_since, until)
        if isinstance(rows, Failure):
            return rows
        found: list[Rehearsal] = []
        for row in rows:
            if row.session_id is None:
                continue
            put = await self._rehearsal_put(rollout, row)
            if isinstance(put, Failure):
                return put
            if not put:
                continue
            shadow = shadow_session_id(rollout.candidate, row.key)
            shadow_events = await parts.log.read(shadow, 0)
            if isinstance(shadow_events, Failure):
                return shadow_events
            real_events = await parts.log.read(row.session_id, 0)
            if isinstance(real_events, Failure):
                return real_events
            found.append(
                rehearsal_of(shadow, row.session_id, shadow_events, real_events)
            )
        return found


def _report_body(
    rollout: Rollout, verdict: StageVerdict, rule: RolloutRule
) -> ReportBody:
    return ReportBody(
        candidate=rollout.candidate,
        stage="shadow",
        rule_hash=rollout_rule_hash(rule),
        within_limits=verdict.why is None,
        why=verdict.why,
        runs=verdict.runs,
        numbers=verdict.numbers,
        wait=False,
        streak_needed=0,
    )
