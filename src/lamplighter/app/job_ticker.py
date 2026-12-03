"""The jobs at each tick: read the file, claim what is due, start and settle runs.

The order is the one that makes a kill at any point safe: the tick's rows
are written before any run starts, a run starts from an inbox row the inbox
keeps once, and settling reads only what is saved.
"""

import dataclasses
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from lamplighter.adapters.drive import replace_flushed
from lamplighter.app.chat import Connectors, Tooling, run_spec
from lamplighter.app.config import Config
from lamplighter.app.config_record import config_record
from lamplighter.core import (
    NO_JOBS,
    JobsReading,
    RunSpec,
    first_reading,
    job_inbound,
    job_of,
    narrowed_sets,
    next_reading,
    run_is_open,
    server_of,
    settle,
    tick,
)
from lamplighter.ports import (
    JOBS_CHANNEL,
    Clock,
    EventLog,
    Failure,
    HealthCheck,
    Inbox,
    JobLedger,
    JobLimits,
    OccurrenceRow,
    Outbound,
    Outbox,
    ScheduledJob,
    config_record_id,
    job_notice_out_id,
    utc_text,
)

JOBS_FILE = "jobs.toml"
LAST_GOOD_FILE = "jobs.last_good.toml"
PROBLEM_NOTICE = (
    "jobs.toml has a problem, so the last good version stays in force."
    " lamplighter jobs check on the Mac shows it."
)
# The words of each refusal's notice, after "not run, because".
LOCAL_MODEL_DOWN = "the local model is not answering"
NOT_OFFERED = "which no reviewed server offers now: lamplighter connectors list"
NEEDS_SIGN_IN = "needs you to sign in again"
HELD_BACK = "is held back until you review it"
# Every reason a job is refused before it starts, each told by its own notice.
REFUSAL_REASONS = (
    "local_model_down",
    "connector_missing",
    "connector_held_back",
    "sign_in_needed",
)
_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class JobParts:
    """What the jobs are read from, written to and started through.

    `folder` is the store's, which holds the jobs file. `local_models()`
    gives the health checks of the models that stay on this Mac in the
    config a private job would run on now, one of which it needs. `tell`
    sends a service notice to Telegram, and `wake` wakes the workers and
    the sender once a tick has put work in. `rehearse(row)` puts the rehearsal
    of an occurrence whose run starts, when one is wanted. `connectors`
    gives the connectors the service's chats hold now, none until its
    tools are built.
    """

    folder: Path
    ledger: JobLedger
    inbox: Inbox
    outbox: Outbox
    log: EventLog
    clock: Clock
    limits: JobLimits
    local_models: Callable[[], Awaitable[Mapping[str, HealthCheck] | Failure]]
    tell: Callable[[str], Awaitable[None]]
    wake: Callable[[], None]
    rehearse: Callable[[OccurrenceRow], Awaitable[Failure | None]]
    connectors: Callable[[], Connectors] = Connectors


class JobTicker:
    """Runs the jobs part of each tick, and keeps which version of the file is in force.

    Callers can rely on this:

    - `begin` reads the file once at start, falling back to its last good
      copy when it fails, before the first `tick`.
    - Each failing version of the file is told once, in the log and on
      Telegram, and leaves the jobs in force as they were.
    - A `Failure` from a store is returned, and nothing after it in the
      tick is done.
    """

    def __init__(self, parts: JobParts) -> None:
        """Start with no jobs in force, until `begin`."""
        self._parts = parts
        self.reading: JobsReading = NO_JOBS
        self._unreadable: str | None = None

    async def begin(self) -> Failure | None:
        """Read the jobs in force at start: the file, or else its last good copy."""
        folder = self._parts.folder
        limits = self._parts.limits
        data = self._read(folder / JOBS_FILE)
        last_good = self._read(folder / LAST_GOOD_FILE)
        kept = None if isinstance(last_good, OSError) else last_good
        if isinstance(data, OSError):
            # A file that cannot be read is not a file with no jobs: the
            # last good copy is in force until it can be, and is not saved
            # again from itself.
            outcome = first_reading(kept, None, limits)
            await self._took(outcome.reading, outcome.tell, None)
        else:
            outcome = first_reading(data, kept, limits)
            await self._took(outcome.reading, outcome.tell, outcome.last_good)
        return None

    async def tick(self) -> Failure | None:
        """Read the file, write the tick's rows, then start and settle each open row."""
        parts = self._parts
        data = self._read(parts.folder / JOBS_FILE)
        if not isinstance(data, OSError):
            outcome = next_reading(self.reading, data, parts.limits)
            await self._took(outcome.reading, outcome.tell, outcome.last_good)
        failed = await self._record()
        if failed is None:
            failed = await self._start_and_settle()
        parts.wake()
        return failed

    async def settled(self, row: OccurrenceRow) -> Failure | None:
        """Settle the row of a job's session after a turn of its run."""
        if row.session_id is None:
            return None
        found = await self._parts.ledger.of_session(row.session_id)
        if found is None or isinstance(found, Failure):
            return found
        if found.state not in ("running", "waiting"):
            return None
        return await self._settle(found)

    async def _took(
        self, reading: JobsReading, tell: bool, last_good: bytes | None
    ) -> None:
        self.reading = reading
        if last_good is not None:
            try:
                replace_flushed(self._parts.folder / LAST_GOOD_FILE, last_good)
            except OSError as error:
                # The file in force is held in memory: only a start after a
                # bad edit would miss this copy.
                _log.warning(
                    "The last good jobs file could not be saved: %s.", error.strerror
                )
        if tell and reading.problem is not None:
            _log.warning("%s", reading.problem)
            await self._parts.tell(PROBLEM_NOTICE)

    async def _record(self) -> Failure | None:
        ledger = self._parts.ledger
        horizons = await ledger.horizons()
        if isinstance(horizons, Failure):
            return horizons
        newest = await ledger.newest_due()
        if isinstance(newest, Failure):
            return newest
        open_jobs = await self._open_jobs()
        if isinstance(open_jobs, Failure):
            return open_jobs
        plan = tick(
            self.reading.in_force, horizons, newest, self._parts.clock.now(), open_jobs
        )
        return await ledger.record_tick(plan.rows, plan.horizons, plan.removed)

    async def _open_jobs(self) -> set[str] | Failure:
        unsettled = await self._parts.ledger.unsettled()
        if isinstance(unsettled, Failure):
            return unsettled
        found: set[str] = set()
        for row in unsettled:
            events = await self._parts.log.read(row.session_id or "", 0)
            if isinstance(events, Failure):
                return events
            if run_is_open(events):
                found.add(row.job_id)
        return found

    async def _start_and_settle(self) -> Failure | None:
        unsettled = await self._parts.ledger.unsettled()
        if isinstance(unsettled, Failure):
            return unsettled
        for row in unsettled:
            failed = await self._start(row)
            if failed is None:
                failed = await self._settle(row)
            if failed is not None:
                return failed
        return None

    async def _start(self, row: OccurrenceRow) -> Failure | None:
        # Done at every tick for every unsettled row, so a kill between the
        # claim and the inbox row loses nothing.
        parts = self._parts
        session_id = row.session_id or ""
        events = await parts.log.read(session_id, 0)
        if isinstance(events, Failure) or events:
            return events if isinstance(events, Failure) else None
        put = await parts.inbox.session_of(JOBS_CHANNEL, row.key)
        if isinstance(put, Failure) or put is not None:
            return put if isinstance(put, Failure) else None
        job, _ = job_of(row)
        told = await self._refusal_told(row)
        if isinstance(told, Failure):
            return told
        if told is not None:
            # A kill came between the notice and the move: finish the
            # refusal it told, even if the model has come up since.
            return await self._move_refused(row, told)
        refusal = await self._refusal(job)
        if isinstance(refusal, Failure):
            return refusal
        if refusal is not None:
            return await self._refuse(row, *refusal)
        # The rehearsal goes in before the brief, so a kill between them
        # puts it again with the brief at the next tick.
        rehearsed = await parts.rehearse(row)
        if rehearsed is not None:
            return rehearsed
        accepted = await parts.inbox.accept(job_inbound(row))
        return accepted if isinstance(accepted, Failure) else None

    async def _refusal(self, job: ScheduledJob) -> tuple[str, str] | Failure | None:
        # The reason a job may not start now, and the words that say why.
        if job.private:
            answers = await self._local_model_answers()
            if isinstance(answers, Failure):
                return answers
            if not answers:
                return "local_model_down", LOCAL_MODEL_DOWN
        if not job.connector_tools:
            return None
        connectors = self._parts.connectors()
        offered = {tool for each in connectors.sets for tool in each.tools}
        missing = [tool for tool in job.connector_tools if tool not in offered]
        if missing:
            return "connector_missing", f"it names {', '.join(missing)}, {NOT_OFFERED}"
        # A server whose tools changed refuses every call until you review
        # it, so a run would only fail at each one.
        named = {server_of(tool) for tool in job.connector_tools}
        held = sorted(named & connectors.held_back.servers())
        if held:
            review = f"lamplighter connectors review {held[0]}"
            return "connector_held_back", f"{held[0]} {HELD_BACK}: {review}"
        return await self._sign_in_refusal(job, connectors)

    async def _sign_in_refusal(
        self, job: ScheduledJob, connectors: Connectors
    ) -> tuple[str, str] | None:
        # Each sign-in must hold through the run: its own seconds from now,
        # as the run settings cap them, and one wait for your yes, which
        # its seconds do not count. A run that waits on several questions
        # may outlast that, and a call then that finds the sign-in ended
        # says so in its result. One the service could not reach now may
        # answer by the call, so the job starts; only one that needs you
        # stops it.
        broker = connectors.broker
        if broker is None:
            return None
        seconds = min(job.max_seconds, self._parts.limits.max_seconds)
        wait = timedelta(seconds=seconds, hours=job.wait_hours)
        until = self._parts.clock.now() + wait
        servers = sorted({server_of(tool) for tool in job.connector_tools})
        for server in (each for each in servers if each in connectors.signed_in):
            report = await broker.ensure_fresh(server, until)
            if report.state == "needs_user":
                return "sign_in_needed", (
                    f"{server} {NEEDS_SIGN_IN}: lamplighter connectors sign-in {server}"
                )
        return None

    async def _local_model_answers(self) -> bool | Failure:
        checks = await self._parts.local_models()
        if isinstance(checks, Failure):
            return checks
        for check in checks.values():
            if await check.health() is None:
                return True
        return False

    async def _refusal_told(self, row: OccurrenceRow) -> str | None | Failure:
        # The reason of the refusal already told for this row, if one was.
        # Each reason has its own notice id, so the id alone says which.
        session_id = row.session_id or ""
        rows = await self._parts.outbox.rows_of(session_id)
        if isinstance(rows, Failure):
            return rows
        ids = {out.out_id for out in rows}
        return next(
            (
                reason
                for reason in REFUSAL_REASONS
                if job_notice_out_id(session_id, row.key, reason) in ids
            ),
            None,
        )

    async def _refuse(
        self, row: OccurrenceRow, reason: str, why: str
    ) -> Failure | None:
        # The notice goes in before the move, so a kill between them sends
        # it once, and the next tick finds it and only moves the row.
        parts = self._parts
        job, zone = job_of(row)
        due = _local_minute(row.due_at, zone.key)
        notice = Outbound(
            out_id=job_notice_out_id(row.session_id or "", row.key, reason),
            session_id=row.session_id or "",
            kind="notice",
            text=f"Job {job.id}, due {due}: not run, because {why}.",
        )
        queued = await parts.outbox.enqueue(notice)
        if isinstance(queued, Failure):
            return queued
        return await self._move_refused(row, reason)

    async def _move_refused(self, row: OccurrenceRow, reason: str) -> Failure | None:
        at = utc_text(self._parts.clock.now())
        return await self._parts.ledger.move(row.key, "refused", reason, at)

    async def _settle(self, row: OccurrenceRow) -> Failure | None:
        parts = self._parts
        session_id = row.session_id or ""
        events = await parts.log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        rows = await parts.outbox.rows_of(session_id)
        if isinstance(rows, Failure):
            return rows
        found = settle(row, events, rows)
        if found is None:
            return None
        at = utc_text(parts.clock.now())
        return await parts.ledger.move(row.key, found.state, found.reason, at)

    def _read(self, path: Path) -> bytes | None | OSError:
        # The bytes, None for a missing file, or why it could not be read,
        # which is logged once while it lasts.
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            return None
        except OSError as error:
            if self._unreadable != error.strerror:
                _log.warning("%s could not be read: %s.", path.name, error.strerror)
                self._unreadable = error.strerror
            return error
        self._unreadable = None
        return data


def _local_minute(at: str, zone: str) -> str:
    return datetime.fromisoformat(at).astimezone(ZoneInfo(zone)).strftime("%H:%M")


def run_limits(config: Config) -> JobLimits:
    """Give the run settings' limits, which a job's own budgets may not pass."""
    run = config.run
    return JobLimits(run.max_steps, run.max_seconds, run.max_micro_dollars)


def job_settings(config: Config, row: OccurrenceRow) -> Config:
    """Give the settings a job's runs keep: the file's, with the job's budgets and wait.

    The job is the one its row holds, as it was when the row was written,
    so a change to the jobs file never changes a run already claimed. A
    budget is never above the run setting in force: the row holds the
    setting of when it was written, which may since have been lowered.
    The wait is in the config id, as every run setting is. The portable id
    stays the given config's.
    """
    job, _ = job_of(row)
    limits = config.run
    run = dataclasses.replace(
        limits,
        max_steps=min(job.max_steps, limits.max_steps),
        max_seconds=min(job.max_seconds, limits.max_seconds),
        max_micro_dollars=min(job.max_micro_dollars, limits.max_micro_dollars),
    )
    policy = dataclasses.replace(config.policy, approval_minutes=job.wait_hours * 60)
    # The job runs on the config it was given, so its runs save that
    # config's portable id, which a later run of the session is built from.
    own = config.stored_as or config_record_id(config_record(config))
    return dataclasses.replace(config, run=run, policy=policy, stored_as=own)


def job_spec(
    config: Config,
    row: OccurrenceRow,
    tooling: Tooling,
    private_tooling: Tooling,
    code_revision: str,
    session_private: bool,
) -> RunSpec:
    """Give a job's run spec: its settings, and the private tools if it is private.

    It is private when the job is, or when the session has become private,
    as when you attach to it with --private.
    """
    job = job_of(row)[0]
    private = job.private or session_private
    each = private_tooling if private else tooling
    # A job runs with no one watching, so it is granted only the connector
    # tools it names, with their sets loaded from the start: it never has
    # the chat's whole grant, nor a load to make.
    sets = narrowed_sets(each.connectors.sets, job.connector_tools)
    granted = Connectors(sets=sets, preloaded=tuple(one.name for one in sets))
    each = dataclasses.replace(each, connectors=granted)
    return run_spec(job_settings(config, row), each, code_revision, private)
