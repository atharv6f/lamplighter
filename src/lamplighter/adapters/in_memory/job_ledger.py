"""A run ledger kept in memory, for tests. It refuses what the real one does."""

import dataclasses
from collections.abc import Mapping, Sequence

from lamplighter.ports import (
    END_STATES,
    Failure,
    JobSkip,
    MailMark,
    OccurrenceRow,
    OccurrenceState,
    RowsQuery,
    SavedMailMark,
    check_move,
    check_tick_rows,
    job_from_json,
)

_SOURCE = "JobLedger/in_memory"


class InMemoryJobLedger:
    """Keeps the rows and horizons in dicts. Satisfies JobLedger.

    A test sets `fail_next` to make the next call give that failure and
    change nothing.
    """

    def __init__(self) -> None:
        self._rows: dict[str, OccurrenceRow] = {}
        self._horizons: dict[str, str] = {}
        self._marks: dict[tuple[str, str], MailMark] = {}
        # Kept as rows are written, so a long simulation stays quick.
        self._newest: dict[str, str] = {}
        self._open: set[str] = set()
        self.fail_next: Failure | None = None

    async def horizons(self) -> Mapping[str, str] | Failure:
        """Give each job's horizon, by job id."""
        return self._failed() or dict(self._horizons)

    async def newest_due(self) -> Mapping[str, str] | Failure:
        """Give the newest `due_at` of each job id that has a row."""
        return self._failed() or dict(self._newest)

    async def record_tick(
        self,
        rows: Sequence[OccurrenceRow],
        horizons: Mapping[str, str],
        removed: Sequence[str],
        marks: Sequence[SavedMailMark] = (),
    ) -> None | Failure:
        """Write one tick's rows, horizons and marks, and remove the horizons named."""
        failed = self._failed() or check_tick_rows(rows, horizons, marks, _SOURCE)
        if failed is not None:
            return failed
        if any(row.key in self._rows for row in rows):
            return Failure(
                kind="conflict",
                effect="none",
                message="A row with this key is already saved.",
                source=_SOURCE,
            )
        for row in rows:
            self._rows[row.key] = row
            newest = self._newest.get(row.job_id, row.due_at)
            self._newest[row.job_id] = max(newest, row.due_at)
            if row.state not in END_STATES:
                self._open.add(row.key)
        self._horizons.update(horizons)
        for job_id in removed:
            self._horizons.pop(job_id, None)
        for saved in marks:
            place = (saved.job_id, saved.account)
            if saved.mark is None:
                self._marks.pop(place, None)
            else:
                self._marks[place] = saved.mark
        return None

    async def mail_marks(self) -> Mapping[tuple[str, str], MailMark] | Failure:
        """Give each job's mark in each account, by job id and account."""
        return self._failed() or dict(self._marks)

    async def unsettled(self) -> tuple[OccurrenceRow, ...] | Failure:
        """Give every row that is `running` or `waiting`, oldest first."""
        failed = self._failed()
        if failed is not None:
            return failed
        open_rows = [self._rows[key] for key in self._open]
        return tuple(sorted(open_rows, key=lambda row: (row.due_at, row.key)))

    async def move(
        self, key: str, state: OccurrenceState, reason: str | None, at: str
    ) -> None | Failure:
        """Move a row to a new state, with its reason, and the time of an end state."""
        row = self._rows.get(key)
        failed = self._failed() or check_move(
            None if row is None else row.state, state, reason, at, _SOURCE
        )
        if failed is not None or row is None:
            return failed
        if row.state == state != "waiting":
            return None
        ended = state in END_STATES
        if ended:
            self._open.discard(key)
        self._rows[key] = dataclasses.replace(
            row,
            state=state,
            reason=None if state == "running" else reason,
            ended_at=at if ended else None,
        )
        return None

    async def rows(self, since: str, limit: int) -> tuple[OccurrenceRow, ...] | Failure:
        """Give the rows due at or after `since`, newest first."""
        failed = self._failed()
        if failed is not None:
            return failed
        found = [row for row in self._rows.values() if row.due_at >= since]
        found.sort(key=lambda row: row.key)
        found.sort(key=lambda row: row.due_at, reverse=True)
        return tuple(found[: max(0, limit)])

    async def page(self, query: RowsQuery) -> tuple[OccurrenceRow, ...] | Failure:
        """Give one page of the rows the query keeps, newest first."""
        failed = self._failed()
        if failed is not None:
            return failed
        found = [row for row in self._rows.values() if _kept(row, query)]
        found.sort(key=lambda row: (row.due_at, row.key), reverse=True)
        return tuple(found[: max(0, query.limit)])

    async def count(self) -> int | Failure:
        """Give how many rows the ledger holds."""
        failed = self._failed()
        if failed is not None:
            return failed
        return len(self._rows)

    async def due_between(
        self, start: str, end: str
    ) -> tuple[OccurrenceRow, ...] | Failure:
        """Give every row due at or after `start` and before `end`, oldest first."""
        failed = self._failed()
        if failed is not None:
            return failed
        found = [row for row in self._rows.values() if start <= row.due_at < end]
        found.sort(key=lambda row: (row.due_at, row.key))
        return tuple(found)

    async def ended_between(
        self, start: str, end: str
    ) -> tuple[OccurrenceRow, ...] | Failure:
        """Give every row that ended at or after `start` and before `end`, in order."""
        failed = self._failed()
        if failed is not None:
            return failed
        found = [
            row
            for row in self._rows.values()
            if row.ended_at is not None and start <= row.ended_at < end
        ]
        found.sort(key=lambda row: (row.ended_at or "", row.key))
        return tuple(found)

    async def of_session(self, session_id: str) -> OccurrenceRow | None | Failure:
        """Give the row whose run is that session, or None for any other session."""
        failed = self._failed()
        if failed is not None:
            return failed
        found = (row for row in self._rows.values() if row.session_id == session_id)
        return next(found, None)

    async def newest_ok(self, job_id: str) -> OccurrenceRow | None | Failure:
        """Give the job's newest row that ended `ok`, or None when none did."""
        failed = self._failed()
        if failed is not None:
            return failed
        ok = [
            row
            for row in self._rows.values()
            if row.job_id == job_id and row.state == "ok"
        ]
        return max(ok, key=lambda row: row.due_at, default=None)

    async def skips(self) -> tuple[JobSkip, ...] | Failure:
        """Give every due time you asked to skip: none, in memory.

        Skips are saved with the act that asks for them, which this store
        cannot take, so it never holds one.
        """
        failed = self._failed()
        if failed is not None:
            return failed
        return ()

    def _failed(self) -> Failure | None:
        failed, self.fail_next = self.fail_next, None
        return failed


def _kept(row: OccurrenceRow, query: RowsQuery) -> bool:
    # Whether the query keeps the row: every filter it sets holds.
    place = (row.due_at, row.key)
    return (
        (query.job_id is None or row.job_id == query.job_id)
        and (query.states is None or row.state in query.states)
        and (query.start is None or row.due_at >= query.start)
        and (query.end is None or row.due_at < query.end)
        and (query.older_than is None or place < query.older_than)
        and not (query.but_looks and _is_look(row))
    )


def _is_look(row: OccurrenceRow) -> bool:
    return job_from_json(row.job_json).watch is not None
