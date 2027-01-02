"""The `run_job` tool: starts one run of a job now.

It asks first, as every change does that no rule of yours allows.
It writes the row a press on "Run now" writes, and the job ticker then
starts it as it starts every row. The run has its own session, its own
question and its own reply, so the chat does not wait for it.
"""

import dataclasses
from datetime import datetime, timedelta

from lamplighter.app.check_hashes import check_hashes, file_bytes
from lamplighter.app.job_tools_parts import (
    JobToolsParts,
    job_named,
    no_such_job,
    refused,
)
from lamplighter.app.saved_jobs import set_up_jobs
from lamplighter.core import by_hand_row
from lamplighter.core.job_kept import row_kept_here
from lamplighter.core.reply_places import row_that_reaches_you
from lamplighter.ports import (
    Failure,
    JsonObject,
    OccurrenceRow,
    Plan,
    RowsQuery,
    ToolEntry,
    ToolResult,
    ToolSpec,
    utc_text,
)

RUN_JOB = "run_job"
LOOKS_BY_ITSELF = "That is a check. It looks by itself, so there is no run to start."
RUNNING = "A run of this job is going on. Its next one can start when that ends."
STARTED = (
    "Started a run of job {id}. It works on its own, and its reply comes to the"
    " person from the job, not here."
)
_PROBE_KIND = "job_run_by_hand"
_OUTPUT_CAP = 2_000
# More than one job has rows for in the seconds a question is open.
_ROWS = 50
_SECOND = timedelta(seconds=1)
_SPEC = ToolSpec(
    RUN_JOB,
    "Run one of the person's jobs once, now, beside its set times, when they"
    " ask for a run. If they ask why one failed, say why, and let them say whether it"
    " runs again. They are asked for a yes. Its reply comes from the job later, not as"
    " this call's result.",
    {
        "type": "object",
        "properties": {"job": {"type": "string", "description": "The job's id."}},
        "required": ["job"],
        "additionalProperties": False,
    },
)


class JobStarts:
    """The one tool that runs a job now. Satisfies ToolProvider."""

    def __init__(self, parts: JobToolsParts) -> None:
        """Read the jobs and write the run's row through `parts`."""
        self._parts = parts

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the tool's entry: a change with no undo, checked before it asks."""
        return (
            ToolEntry(
                _SPEC,
                "irreversible",
                _OUTPUT_CAP,
                taints=False,
                outward=False,
                outside=False,
                seen_by_others=False,
                checked_first=True,
            ),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give `job:<id>`."""
        del name
        return f"job:{arguments.get('job')}"

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: the tool is a change, which is planned and applied."""
        del arguments, confirmed
        return refused(f"{name} is not a read.")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Give the run's row as its probe, or say why no run can start."""
        row = await self._row(arguments, self._parts.clock.now())
        if not isinstance(row, OccurrenceRow):
            return row
        return Plan(
            target=self.target(name, arguments),
            probe={
                "kind": _PROBE_KIND,
                "store": str(self._parts.folder),
                "job": row.job_id,
                "at": row.due_at,
            },
            undo=None,
            press_is_enough=True,
        )

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Write the row of the run, due at the second of the plan.

        A run that began while the question was open refuses this one. The
        ledger answers in one step each, with nothing between the look and
        the write, so the ticker can't start another run in between.
        """
        del name, confirmed
        at = str((plan.probe or {}).get("at"))
        row = await self._row(arguments, datetime.fromisoformat(at))
        if not isinstance(row, OccurrenceRow):
            return row
        written = await self._parts.ledger.record_tick((row,), {}, ())
        if isinstance(written, Failure):
            return dataclasses.replace(written, source=RUN_JOB)
        return ToolResult(STARTED.format(id=row.job_id), is_error=False, effect="done")

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether the ledger holds the probe's run, or None for another probe."""
        store = str(self._parts.folder)
        if probe.get("kind") != _PROBE_KIND or probe.get("store") != store:
            return None
        at = str(probe.get("at"))
        # Only that second's rows, since many may have come after a long stop.
        end = utc_text(datetime.fromisoformat(at) + _SECOND)
        rows = await self._parts.ledger.page(
            RowsQuery(job_id=str(probe.get("job")), start=at, end=end)
        )
        if isinstance(rows, Failure):
            return None
        return any(row.mode == "by_hand" for row in rows)

    async def _row(
        self, arguments: JsonObject, now: datetime
    ) -> OccurrenceRow | ToolResult | Failure:
        jobs = await set_up_jobs(self._parts.saved)
        if isinstance(jobs, Failure):
            return jobs
        job_id = str(arguments.get("job"))
        job = job_named(self._parts, jobs, job_id)
        if job is None:
            return no_such_job(self._parts, jobs, job_id)
        if job.watch is not None:
            return refused(LOOKS_BY_ITSELF)
        going = await self._parts.ledger.unsettled()
        if isinstance(going, Failure):
            return going
        if any(row.job_id == job.id for row in going):
            return refused(RUNNING)
        since = utc_text(now.replace(microsecond=0))
        taken = await self._parts.ledger.page(
            RowsQuery(job_id=job.id, start=since, limit=_ROWS)
        )
        if isinstance(taken, Failure):
            return taken
        hashes = check_hashes(self._parts.folder, (job,), file_bytes)
        here = await self._parts.starts_here(job.model)
        if isinstance(here, Failure):
            return here
        row = by_hand_row(job, hashes, now, {row.key for row in taken})
        reaching = row_that_reaches_you(row, self._parts.phone_paired())
        return row_kept_here(reaching, here)
