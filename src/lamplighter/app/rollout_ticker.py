"""The rollout at each tick: a candidate past the gate rehearses beside your jobs.

The service moves a candidate that passed the gate into shadow, takes off
one whose gate ran on other code, and puts a rehearsal of each job it
starts while the shadow needs one. The rows say everything: a kill at any
point leaves rows the next tick reads and carries on from.
"""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta

from lamplighter.core import (
    Rehearsal,
    RolloutRule,
    job_of,
    rehearsal_of,
    shadow_inbound,
    shadow_room,
)
from lamplighter.ports import (
    SHADOW_CHANNEL,
    Approval,
    Clock,
    EventLog,
    Failure,
    IdSource,
    Inbox,
    JobLedger,
    MoveBody,
    MoveRow,
    OccurrenceRow,
    Rollout,
    RolloutLedger,
    ShadowMove,
    WithdrawnMove,
    rollout_state,
    shadow_session_id,
    utc_text,
)

# How many hex characters of a config id a notice shows.
SHOWN = 8
# The failures of an append that are the ledger's rules refusing the row,
# not the store failing: logged, and the tick goes on.
_REFUSED = ("conflict", "invalid_input")
_log = logging.getLogger(__name__)


def shadow_notice(candidate: str) -> str:
    """Tell you a candidate passed the gate and rehearses beside your jobs."""
    return (
        f"Candidate {candidate[:SHOWN]} passed the gate. It is rehearsing beside"
        " your next jobs and doing nothing."
    )


def code_changed_notice(candidate: str) -> str:
    """Tell you a candidate was taken off your jobs because the code changed."""
    shown = candidate[:SHOWN]
    return (
        f"Candidate {shown} was taken off your jobs: the code changed since its"
        f" gate. Nothing else changed. lamplighter loop try {shown} runs the gate"
        " on the new code."
    )


@dataclass(frozen=True)
class RolloutParts:
    """What the rollout is read from, written to and told through.

    `rule` is the rollout's rule from the checkout, or why it could not be
    read, in which case no rollout moves. `code_revision` is the service's
    own. `tell` sends a service notice to Telegram.
    """

    rollout: RolloutLedger
    jobs: JobLedger
    inbox: Inbox
    log: EventLog
    clock: Clock
    ids: IdSource
    code_revision: str
    rule: RolloutRule | Failure
    tell: Callable[[str], Awaitable[None]]


class RolloutTicker:
    """Moves the candidate in rollout at each tick, and rehearses jobs in shadow.

    Callers can rely on this:

    - A candidate whose `gate_passed` is at another code revision than the
      service's is withdrawn, `code_changed`, and you are told.
    - A candidate at `gate_passed` moves to `shadow`, approved by the rule
      `gate_passed`, and you are told.
    - Each row is told once at most: a kill between a row and its notice
      loses the notice.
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
        if isinstance(self._parts.rule, Failure):
            return None
        rows = await self._parts.rollout.rows()
        if isinstance(rows, Failure):
            return rows
        rollout = rollout_state(rows).rollout
        if rollout is None:
            return None
        if not self._same_code(rollout):
            withdrawn = WithdrawnMove(
                stage="withdrawn",
                candidate=rollout.candidate,
                approved_by=Approval(kind="rule", rule="code_changed"),
                why="code_changed",
            )
            notice = code_changed_notice(rollout.candidate)
            return await self._moved(withdrawn, notice)
        if rollout.stage == "gate_passed":
            shadow = ShadowMove(
                stage="shadow",
                candidate=rollout.candidate,
                approved_by=Approval(kind="rule", rule="gate_passed"),
            )
            return await self._moved(shadow, shadow_notice(rollout.candidate))
        return None

    async def rehearse(self, row: OccurrenceRow) -> Failure | None:
        """Put the rehearsal of a job's occurrence, when the shadow has room for it.

        Called as the occurrence's run starts, before its brief is put, so
        a kill between the two puts the rehearsal again with the brief,
        and the inbox keeps it once. Only an occurrence due since the
        shadow began, of a job that is not private, is rehearsed, and only
        while the counted and open rehearsals are fewer than the rule's.
        """
        rule = self._parts.rule
        if isinstance(rule, Failure) or job_of(row)[0].private:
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
            shadow_inbound(row, rollout.candidate)
        )
        return accepted if isinstance(accepted, Failure) else None

    def _same_code(self, rollout: Rollout) -> bool:
        # The gate measured the candidate on its own code revision.
        return rollout.gate_passed.code_revision == self._parts.code_revision

    async def _moved(self, body: MoveBody, notice: str) -> Failure | None:
        parts = self._parts
        row = MoveRow(
            kind="move",
            row_id=parts.ids.new_id(),
            at=utc_text(parts.clock.now()),
            by="service",
            code_revision=parts.code_revision,
            body=body,
        )
        failed = await parts.rollout.append(row)
        if failed is not None and failed.kind in _REFUSED:
            _log.warning("The rollout's %s was refused: %s", body.stage, failed.message)
            return None
        if failed is not None:
            return failed
        await parts.tell(notice)
        return None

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
