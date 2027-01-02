"""Writes where a job stands when one of its runs ended well."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.job_ending import JobEnding
from lamplighter.core.job_past import PastReader, readable_standing
from lamplighter.core.run_view import RunView
from lamplighter.core.taint import holds_outside_text
from lamplighter.ports import (
    Event,
    EventLog,
    Failure,
    JobStore,
    OccurrenceRow,
    Standing,
    fitting_standing,
    run_asker,
)


@dataclass(frozen=True, slots=True)
class RunToStand:
    """A job's run that is ending: its row, its session's events and what it said."""

    row: OccurrenceRow
    events: Sequence[Event]
    kept_here: bool
    said: JobEnding


def ended_well(view: RunView, reason: str, said: JobEnding | None) -> bool:
    """Say whether a job's run did its work, so what it says of the job counts.

    A run that failed or couldn't finish leaves where the job stands as it
    was, and shows by itself.
    """
    if reason != "done" or said is None or said.ending == "could_not_finish":
        return False
    return view.verdict is None or view.verdict.outcome != "fail"


async def write_standing(
    run: RunToStand, jobs: JobStore, log: EventLog
) -> Failure | None:
    """Save where the run's job stands: its headline, and what it said changed.

    What the run left out is kept from before, with the marks and the session
    of the run that wrote it. A second write after a kill saves the same again.
    """
    every = await jobs.all()
    if isinstance(every, Failure):
        return every
    saved = next((one for one in every if one.job.id == run.row.job_id), None)
    if saved is None:
        # You removed the job while its run was going.
        return None
    # What a run kept on this Mac wrote is not carried into a run that isn't,
    # whose words a later run may send to a model elsewhere.
    reader = PastReader(run_asker(run.kept_here))
    before = await readable_standing(saved.standing, reader, log)
    if isinstance(before, Failure):
        return before
    return await jobs.stand(run.row.job_id, fitting_standing(_standing(run, before)))


def _standing(run: RunToStand, before: Standing | None) -> Standing:
    said = run.said
    outside = any(map(holds_outside_text, run.events))
    line, following = said.stands, said.next
    line_from = next_from = None
    if before is not None and line is None and before.line:
        line, line_from = before.line, before.line_from or before.session_id
    if before is not None and following is None and before.next:
        following, next_from = before.next, before.next_from or before.session_id
    if before is not None and (line_from or next_from):
        outside = outside or before.outside
    return Standing(
        headline=said.headline,
        line=line or "",
        next=following or (),
        due_at=run.row.due_at,
        session_id=run.row.session_id or "",
        outside=outside,
        kept_here=run.kept_here,
        line_from=line_from,
        next_from=next_from,
        over=said.over,
    )
