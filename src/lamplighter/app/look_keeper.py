"""Keeps what the looks of your checks found, and what each failed one still owes."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from lamplighter.core.job_runs import Settled, job_of
from lamplighter.core.look_past import LookStores, before_a_look
from lamplighter.core.look_result import (
    TOLD_AFTER,
    OwedMail,
    failed_in_a_row,
    findings_of,
    owed_mail,
    trouble_of,
)
from lamplighter.core.watch_words import looks_at_words
from lamplighter.ports import (
    CameBefore,
    Clock,
    Event,
    EventLog,
    Failure,
    FindingStore,
    JobLedger,
    JobStore,
    OccurrenceRow,
    RowsQuery,
    ScheduledJob,
    utc_text,
)

# How many of a check's times are read for its failed looks since the last good one.
# A check that has failed this often in a row has long said so.
_LOOKED_BACK = 50


@dataclass(frozen=True)
class LookParts:
    """What a check's looks are read from and kept in."""

    saved: JobStore
    findings: FindingStore
    ledger: JobLedger
    log: EventLog
    clock: Clock


class LookKeeper:
    """The part of the jobs' tick that is only for checks.

    Callers can rely on this:

    - `keep` is called with a look's end before its row is settled. It keeps each
      thing the look found, and that the check can't look when this was its second
      failure in a row. Called again for the same end it changes nothing.
    - Nothing is told here: that is the teller's, once the time has come.
    - A `Failure` from a store is returned.
    """

    def __init__(self, parts: LookParts) -> None:
        """Start with nothing read."""
        self._parts = parts

    async def before(self, job: ScheduledJob) -> CameBefore | None | Failure:
        """Give what a look that starts now is told of what came before."""
        parts = self._parts
        return await before_a_look(
            job, LookStores(parts.saved, parts.findings, parts.log)
        )

    async def owed(
        self, jobs: Sequence[ScheduledJob]
    ) -> Mapping[str, OwedMail] | Failure:
        """Give the email that the failed looks of each check left, by its id."""
        found: dict[str, OwedMail] = {}
        for job in jobs:
            if job.watch is None or job.watch.account is None:
                continue
            rows = await self._rows(job.id, None)
            if isinstance(rows, Failure):
                return rows
            owed = owed_mail(rows, self._parts.clock.now())
            if owed is not None:
                found[job.id] = owed
        return found

    async def keep(
        self, row: OccurrenceRow, ended: Settled, events: Sequence[Event]
    ) -> Failure | None:
        """Keep what the look of `row` found, as it ends as `ended`."""
        findings = findings_of(row, events)
        rows = await self._rows(row.job_id, row)
        if isinstance(rows, Failure):
            return rows
        before = failed_in_a_row(rows)
        settled = replace(row, state=ended.state, reason=ended.reason)
        # One that was no trouble of the check's leaves the count as it was, and the
        # second failure is told once.
        if before < failed_in_a_row((settled, *rows)) == TOLD_AFTER:
            watch = job_of(row).watch
            assert watch is not None
            at = utc_text(self._parts.clock.now())
            findings.append(trouble_of(row, looks_at_words(watch), at))
        return await self._parts.findings.save(findings) if findings else None

    async def _rows(
        self, job_id: str, before: OccurrenceRow | None
    ) -> tuple[OccurrenceRow, ...] | Failure:
        place = None if before is None else (before.due_at, before.key)
        query = RowsQuery(job_id=job_id, older_than=place, limit=_LOOKED_BACK)
        return await self._parts.ledger.page(query)
