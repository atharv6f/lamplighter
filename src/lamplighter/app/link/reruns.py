"""The reads of `reruns`: where two runs differ, and where a check began to fail."""

from collections.abc import Mapping, Sequence

from lamplighter.app.link.act_runner import ActRow
from lamplighter.app.link.ask_again import rerun_ask_again
from lamplighter.app.link.configs import parts_of_versions
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.run_log import log_as_seen
from lamplighter.app.link.wire_developer import DeveloperParts
from lamplighter.core.check_began_failing import RunChecked, began_failing
from lamplighter.core.event_types import CHECK_VERDICT
from lamplighter.core.link import marked
from lamplighter.core.run_compare import calls_saved, first_difference
from lamplighter.ports import RUN_STARTED, Event, Failure, JsonObject, RowsQuery
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import PAGE, Refusal, refusal

NO_RUN = "No run has that id."
NOT_STORED = "A config of these runs is no longer stored, so its parts cannot be shown."
# The triggers of a job's own runs: the runs its check judges. A run you
# start in a job's session is judged by the claims check, not the job's.
_JOB_TRIGGERS = ("job", "repair")


async def record_compare(
    context: LinkContext, params: records.RecordCompareParams
) -> records.RecordCompareReturns | Refusal | Failure:
    """Give where two runs differ: their configs, their code, and the first model call.

    The config's parts are those `config.diff` gives. When either config is
    no longer stored there are none to give: the line says so, and the rest
    is still given.
    """
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    sides: list[tuple[JsonObject, list[Event]]] = []
    for run_id in (params.first, params.second):
        side = await _run(context, run_id, head)
        if isinstance(side, Refusal | Failure):
            return side
        sides.append(side)
    (first, first_events), (second, second_events) = sides
    config_differs = first.get("config_id") != second.get("config_id")
    parts = await _parts(context, first, second) if config_differs else ()
    if isinstance(parts, Failure):
        return parts
    differs = first_difference(
        calls_saved(first_events, params.first),
        calls_saved(second_events, params.second),
    )
    lines = [] if parts is not None else [NOT_STORED]
    if differs is not None:
        lines.append(differs.line)
    difference = records.RunDifference(
        config_differs=config_differs,
        code_differs=first.get("code_revision") != second.get("code_revision"),
        parts=() if parts is None else parts,
        first_step=None if differs is None else differs.call,
        line=marked(" ".join(lines), "harness") if lines else None,
    )
    return records.RecordCompareReturns(difference=difference, at_pos=head)


async def record_first_failure(
    context: LinkContext, params: records.RecordFirstFailureParams
) -> records.RecordFirstFailureReturns | Failure:
    """Give where the job's check began to fail: the newest stretch of failures.

    A job with no run that failed, or with no saved run at all, gives nulls.
    """
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    sessions = await _sessions_of(context, params.job)
    if isinstance(sessions, Failure):
        return sessions
    runs: list[tuple[int, RunChecked]] = []
    for session_id in sessions:
        events = await context.log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        runs.extend(_checked([event for event in events if event.pos <= head]))
    found = began_failing([run for _, run in sorted(runs, key=lambda run: run[0])])
    if found is None:
        return records.RecordFirstFailureReturns(at_pos=head)
    passed = found.passed
    return records.RecordFirstFailureReturns(
        config=found.failed.config_id,
        before=None if passed is None else passed.config_id,
        failed_run=found.failed.run_id,
        passed_run=None if passed is None else passed.run_id,
        at_pos=head,
    )


async def _run(
    context: LinkContext, run_id: str, head: int
) -> tuple[JsonObject, list[Event]] | Refusal | Failure:
    # The run's `run_started` payload, and its session's events up to `head`.
    session_id = await context.log.session_of_run(run_id)
    if isinstance(session_id, Failure):
        return session_id
    if session_id is None:
        return refusal("no_such", NO_RUN)
    # A re-run from a step is compared as its turn saw it, its first calls
    # the first run's.
    events = await log_as_seen(context.log, session_id)
    if isinstance(events, Failure):
        return events
    events = [event for event in events if event.pos <= head]
    started = next(
        (e for e in events if e.type == RUN_STARTED and e.run_id == run_id), None
    )
    if started is None:
        return refusal("no_such", NO_RUN)
    return started.payload, events


async def _parts(
    context: LinkContext, first: JsonObject, second: JsonObject
) -> tuple[records.ConfigPart, ...] | None | Failure:
    # The parts in which the second run's config differs, or None when
    # either config is not stored, so there are none to show.
    old, new = first.get("config_id"), second.get("config_id")
    if not isinstance(old, str) or not isinstance(new, str):
        return None
    parts = await parts_of_versions(context, old, new)
    return None if isinstance(parts, Refusal) else parts


async def _sessions_of(context: LinkContext, job_id: str) -> list[str] | Failure:
    # The session of each occurrence of the job that ran, a page at a time.
    ledger = context.own.get(DeveloperParts).jobs
    found: list[str] = []
    older_than: tuple[str, str] | None = None
    while True:
        rows = await ledger.page(
            RowsQuery(job_id=job_id, older_than=older_than, limit=PAGE)
        )
        if isinstance(rows, Failure):
            return rows
        found.extend(row.session_id for row in rows if row.session_id is not None)
        if len(rows) < PAGE:
            return found
        older_than = (rows[-1].due_at, rows[-1].key)


def _checked(events: Sequence[Event]) -> list[tuple[int, RunChecked]]:
    # Each run of the job in the session whose check passed or failed, with
    # the place its start was saved at, so runs of many sessions can be put
    # in order. A run carries one verdict.
    started = {
        e.run_id: e
        for e in events
        if e.type == RUN_STARTED
        and e.run_id is not None
        and e.payload.get("trigger") in _JOB_TRIGGERS
    }
    verdicts = {
        e.run_id: e.payload.get("outcome")
        for e in events
        if e.type == CHECK_VERDICT and e.run_id in started
    }
    found: list[tuple[int, RunChecked]] = []
    for run_id, outcome in verdicts.items():
        if outcome not in ("pass", "fail"):
            continue
        config = started[run_id].payload.get("config_id")
        run = RunChecked(
            run_id=run_id,
            config_id=config if isinstance(config, str) else None,
            passed=outcome == "pass",
        )
        found.append((started[run_id].pos, run))
    return found


READS: Mapping[str, ReadHandler] = {
    "record.compare": record_compare,
    "record.first_failure": record_first_failure,
}

ACTS: Mapping[str, ActRow] = {"rerun.ask_again": ActRow(handler=rerun_ask_again)}
