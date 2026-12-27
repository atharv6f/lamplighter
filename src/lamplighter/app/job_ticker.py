"""The jobs at each tick: read the file, claim what is due, start and settle runs.

The order is the one that makes a kill at any point safe: the tick's rows
are written before any run starts, a run starts from an inbox row the inbox
keeps once, and settling reads only what is saved.
"""

import dataclasses
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

from lamplighter.adapters.drive import replace_flushed
from lamplighter.app.chat import Connectors, Tooling, run_spec
from lamplighter.app.check_hashes import check_hashes, file_bytes
from lamplighter.app.config import Config
from lamplighter.app.config_record import config_record
from lamplighter.app.jobs_file_lock import JOBS_FILE, LAST_GOOD_FILE
from lamplighter.app.link.tell import BEGAN, Telling, Told
from lamplighter.app.sign_in_state import signed_in_at
from lamplighter.core import (
    CLAIMS_REF,
    MAX_REPAIRS,
    NO_CONFIG_REASON,
    NO_CONFIG_WHY,
    NO_JOBS,
    JobsReading,
    ReadOutcome,
    Repair,
    RunLimits,
    RunSpec,
    WakePages,
    catch_up_ends,
    first_reading,
    held_to,
    job_ask,
    job_inbound,
    job_of,
    job_run_spec,
    named_account,
    narrowed_sets,
    next_reading,
    refusal_notice,
    rehearsal_row,
    repair_inbound,
    run_is_open,
    server_of,
    sets_for,
    settle,
    tick,
)
from lamplighter.ports import (
    CLAIMS,
    JOBS_CHANNEL,
    MISSING_CHECK,
    SIGN_IN_NEEDED,
    CheckRef,
    Clock,
    CodeRepos,
    CredentialBroker,
    EventLog,
    Failure,
    HealthCheck,
    Inbound,
    Inbox,
    JobLedger,
    JobsFile,
    OccurrenceRow,
    Outbox,
    ScheduledJob,
    WorkspaceInfo,
    awaited_account,
    config_record_id,
    job_notice_out_id,
    sign_in_wait_reason,
    utc_text,
    where_to_sign_in,
)

PROBLEM_NOTICE = (
    "jobs.toml has a problem, so the last good version stays in force."
    " lamplighter jobs check on the Mac shows it."
)
LOADS_NOTICE = "jobs.toml loads again, and its jobs are in force."
# The words of each refusal's notice, after "not run, because".
LOCAL_MODEL_DOWN = "the local model is not answering"
NOT_OFFERED = "which no reviewed server offers now: lamplighter connectors list"
# The most of a wait for your yes that a sign-in must hold through.
SIGN_IN_WAIT_HOURS = 12
# How long a job's run is taken to need, to judge a sign-in by, where the job
# has no limit on its time.
USUAL_JOB_SECONDS = 3_600
NEEDS_SIGN_IN = "needs you to sign in again"
HELD_BACK = "is held back until you review it"
ONLY_PRIVATE = (
    "you use {account} only in private chats now. Give the job another account, or"
    " use that one in more chats"
)
CHECK_MISSING = "its check {check} is not in the checks folder, or cannot be read"
SKILL_MISSING = "its skill {skill} is not in use. Put it back, or change the job"
# The reason of a job you paused or removed while it waited to start.
CALLED_OFF = "called_off"
# Every reason a job is refused before it starts, each told by its own notice.
REFUSAL_REASONS = (
    "check_missing",
    "skill_missing",
    NO_CONFIG_REASON,
    "local_model_down",
    "connector_missing",
    "connector_held_back",
    SIGN_IN_NEEDED,
)
_log = logging.getLogger(__name__)


async def _no_workspaces() -> tuple[WorkspaceInfo, ...]:
    # With coding off no copy was ever made.
    return ()


def _never_paused() -> bool:
    return False


@dataclass(frozen=True)
class JobParts:
    """What the jobs are read from, written to and started through.

    `folder` is the store's, which holds the jobs file. `local_models()`
    gives the health checks of the models on this Mac that runs may call on
    the config a private job would run on now, one of which it needs, or None
    when no config is in use. `skills()` gives the names of the skills of the
    config in use, or None when there is none. `tell`
    sends a service notice to Telegram, and `wake` wakes the workers and
    the sender once a tick has put work in. `rehearse(row)` puts the rehearsal
    of an occurrence whose run starts, when one is wanted. `connectors`
    gives the connectors the service's chats hold now, none until its
    tools are built. `workspaces()` lists every copy, discarded ones too,
    none while coding is off, for the copy a coding job asks for. `paused()`
    says whether you have all work paused, read at each tick.
    """

    folder: Path
    ledger: JobLedger
    inbox: Inbox
    outbox: Outbox
    log: EventLog
    clock: Clock
    repos: CodeRepos
    local_models: Callable[[], Awaitable[Mapping[str, HealthCheck] | None | Failure]]
    skills: Callable[[], Awaitable[frozenset[str] | None | Failure]]
    tell: Telling
    wake: Callable[[], None]
    rehearse: Callable[[OccurrenceRow], Awaitable[Failure | None]]
    connectors: Callable[[], Connectors] = Connectors
    workspaces: Callable[[], Awaitable[tuple[WorkspaceInfo, ...] | Failure]] = (
        _no_workspaces
    )
    paused: Callable[[], bool] = _never_paused


class JobTicker:
    """Runs the jobs part of each tick, and keeps which version of the file is in force.

    Callers can rely on this:

    - `begin` reads the file once at start, falling back to its last good
      copy when it fails, before the first `tick`.
    - Each failing version of the file is told once, in the log and as a
      notice, and leaves the jobs in force as they were. Once a version
      loads again, that is told once too.
    - While all work is paused, no due time is claimed and no job is
      started, as while the Mac sleeps. After it, each job is caught up as
      after a sleep. The file is still read, and a run that ended is settled.
    - A `Failure` from a store is returned, and nothing after it in the
      tick is done.
    """

    def __init__(self, parts: JobParts) -> None:
        """Start with no jobs in force, until `begin`."""
        self._parts = parts
        self.reading: JobsReading = NO_JOBS
        # Whether the file's own bytes were in force after the last read. The
        # end of a failing stretch is told when they come back into force.
        self._file_in_force = False
        # Why each file that cannot be read could not be, until it can.
        self._unreadable: dict[Path, str | None] = {}
        # The accounts whose sign-in the last tick found ended, for a job
        # that is due and waits to start.
        self.awaited_accounts: frozenset[str] = frozenset()
        # When the sign-in was made that did not hold for this long, by its
        # server, so its provider is not asked again at each tick.
        self._did_not_hold: dict[tuple[str, timedelta], datetime] = {}

    async def begin(self) -> Failure | None:
        """Read the jobs in force at start: the file, or else its last good copy."""
        folder = self._parts.folder
        repos = self._parts.repos
        data = self._read(folder / JOBS_FILE)
        last_good = self._read(folder / LAST_GOOD_FILE)
        outcome = start_outcome(data, last_good, repos)
        return await self._took(outcome, from_file=not isinstance(data, OSError))

    async def tick(self) -> Failure | None:
        """Read the file, write the tick's rows, then start and settle each open row."""
        parts = self._parts
        data = self._read(parts.folder / JOBS_FILE)
        if not isinstance(data, OSError):
            outcome = next_reading(self.reading, data, parts.repos)
            failed = await self._took(outcome, from_file=True)
            if failed is not None:
                return failed
        failed = None if parts.paused() else await self._record()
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

    async def _took(self, outcome: ReadOutcome, from_file: bool) -> Failure | None:
        # `from_file` says the reading came from the file's bytes, and not
        # from its last good copy because the file could not be read.
        reading = outcome.reading
        self.reading = reading
        last_good = outcome.last_good
        if last_good is not None:
            try:
                replace_flushed(self._parts.folder / LAST_GOOD_FILE, last_good)
            except OSError as error:
                # The file in force is held in memory: only a start after a
                # bad edit would miss this copy.
                _log.warning(
                    "The last good jobs file could not be saved: %s.", error.strerror
                )
        in_force = from_file and _loaded(reading)
        was_in_force = self._file_in_force
        self._file_in_force = in_force
        if outcome.tell and reading.problem is not None:
            return await self._problem_told(reading)
        if in_force and not was_in_force:
            # The end is looked for at the start too, which cannot know how
            # the last process left the stretch. A missing file, or the last
            # good copy, is no version of the file in force, so not its end.
            told = Told("jobs_file", LOADS_NOTICE, needs_you=False)
            return await self._parts.tell.ended(told)
        return None

    async def _problem_told(self, reading: JobsReading) -> Failure | None:
        # A failing version is a stretch of its own, named by its hash, so a
        # restart that reads it again tells nothing new.
        _log.warning("%s", reading.problem)
        episode = f"{reading.failing_hash}{BEGAN}"
        told = Told("jobs_file", PROBLEM_NOTICE, needs_you=True, episode=episode)
        return await self._parts.tell.tell(told)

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
        skips = await ledger.skips()
        if isinstance(skips, Failure):
            return skips
        plan = tick(
            self.reading.in_force,
            horizons,
            newest,
            self._parts.clock.now(),
            open_jobs,
            self._check_hashes(),
            {(skip.job_id, skip.due_at) for skip in skips},
        )
        return await ledger.record_tick(plan.rows, plan.horizons, plan.removed)

    def rehearsal_row(self, key: str) -> OccurrenceRow | None:
        """Give the row of a rehearsal you asked for, from the jobs in force now.

        None once its job is gone. The jobs are those the next tick would
        put in force, as the link shows them, so a job saved since the last
        tick can be rehearsed at once. Nothing is told or saved here.
        """
        in_force = self._in_force_now()
        hashes = check_hashes(self._parts.folder, in_force, file_bytes)
        return rehearsal_row(key, in_force, hashes)

    def _in_force_now(self) -> JobsFile | None:
        data = file_bytes(self._parts.folder / JOBS_FILE)
        if isinstance(data, OSError):
            return self.reading.in_force
        return next_reading(self.reading, data, self._parts.repos).reading.in_force

    def _check_hashes(self) -> dict[str, str | None]:
        # A file that cannot be read is logged once while it lasts.
        return check_hashes(self._parts.folder, self.reading.in_force, self._read)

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
        self.awaited_accounts = frozenset()
        for row in unsettled:
            if self._parts.paused():
                # It still waits for its sign-in, so you are not told again.
                account = awaited_account(row)
                failed = None
                self.awaited_accounts |= frozenset() if account is None else {account}
            else:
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
            # refusal it told, even if the model has come up or the check
            # come back since.
            return await self._move_refused(row, told)
        refusal = await self._refusal(row, job)
        if isinstance(refusal, Failure):
            return refusal
        if awaited_account(row) is not None and not self._is_on(row):
            # You paused or removed the job while it waited, so it never
            # starts, and you need no notice of what you did yourself.
            return await self._move_refused(row, CALLED_OFF)
        if refusal is not None:
            return await self._wait_or_refuse(row, job, *refusal)
        return await self._put_in(row, job)

    def _is_on(self, row: OccurrenceRow) -> bool:
        # A run you started by hand runs a paused job too. The file is read
        # again, as you may have changed it while an account's provider was
        # asked about the sign-in.
        in_force = self._in_force_now()
        jobs = () if in_force is None else in_force.jobs
        return any(
            job.id == row.job_id and (job.enabled or row.mode == "by_hand")
            for job in jobs
        )

    async def _put_in(self, row: OccurrenceRow, job: ScheduledJob) -> Failure | None:
        parts = self._parts
        # The rehearsal goes in before the brief, so a kill between them
        # puts it again with the brief at the next tick.
        rehearsed = await parts.rehearse(row)
        if rehearsed is not None:
            return rehearsed
        brief = await self._brief(self._as_it_starts(row), job)
        if isinstance(brief, Failure):
            return brief
        accepted = await parts.inbox.accept(brief)
        if isinstance(accepted, Failure) or row.state == "running":
            return accepted if isinstance(accepted, Failure) else None
        # It waited for a sign-in until now. A kill before this move leaves
        # it shown as waiting until its run's first turn settles it.
        return await parts.ledger.move(row.key, "running", None, self._now_text())

    def _as_it_starts(self, row: OccurrenceRow) -> OccurrenceRow:
        # One that waited for your sign-in starts later than it was claimed,
        # and its brief tells the model when it runs, as a catch-up's does.
        if row.state != "waiting":
            return row
        mode = "catch_up" if row.mode == "on_time" else row.mode
        return replace(row, mode=mode, claimed_at=self._now_text())

    async def _wait_or_refuse(
        self, row: OccurrenceRow, job: ScheduledJob, reason: str, why: str
    ) -> Failure | None:
        # A sign-in is yours to make, and you may make it within the hour,
        # so the job waits for it for as long as it could still catch up.
        # Each tick starts it afresh, and the job's later times are skipped
        # meanwhile as they are behind any run that is open.
        # Only the reason of such a wait names an account.
        refused_as, _, account = reason.partition(":")
        now = self._now_text()
        ends = catch_up_ends(row.due_at, job.catch_up_hours)
        if not account or now >= ends:
            return await self._refuse(row, refused_as, why)
        self.awaited_accounts |= {account}
        return await self._parts.ledger.move(row.key, "waiting", reason, now)

    def _now_text(self) -> str:
        return utc_text(self._parts.clock.now())

    async def _brief(self, row: OccurrenceRow, job: ScheduledJob) -> Inbound | Failure:
        # A coding job's brief asks for the job's copy, which the list of
        # copies gives the generation of.
        if job.code is None:
            return job_inbound(row, None)
        workspaces = await self._parts.workspaces()
        if isinstance(workspaces, Failure):
            return workspaces
        return job_inbound(row, job_ask(job, workspaces))

    async def _refusal(
        self, row: OccurrenceRow, job: ScheduledJob
    ) -> tuple[str, str] | Failure | None:
        # The reason a job may not start now, and the words that say why. A
        # missing check or skill is said first: it stays missing however long
        # you wait, while the local model or a connector may come back.
        missing = _missing_check(row, job)
        if missing is not None:
            return "check_missing", CHECK_MISSING.format(check=missing)
        return (
            await self._skill_refusal(job)
            or await self._model_refusal(job)
            or await self._connector_refusal(job, awaited_account(row))
        )

    async def _skill_refusal(
        self, job: ScheduledJob
    ) -> tuple[str, str] | Failure | None:
        # A job you told to work by a skill would do its work another way
        # without it, and its result would not say so.
        if job.skill is None:
            return None
        names = await self._parts.skills()
        if isinstance(names, Failure):
            return names
        if names is None:
            return NO_CONFIG_REASON, NO_CONFIG_WHY
        if job.skill in names:
            return None
        return "skill_missing", SKILL_MISSING.format(skill=job.skill)

    async def _model_refusal(
        self, job: ScheduledJob
    ) -> tuple[str, str] | Failure | None:
        if not job.private:
            return None
        answers = await self._local_model_answers()
        if answers is None:
            return NO_CONFIG_REASON, NO_CONFIG_WHY
        if isinstance(answers, Failure):
            return answers
        return None if answers else ("local_model_down", LOCAL_MODEL_DOWN)

    async def _connector_refusal(
        self, job: ScheduledJob, awaited: str | None
    ) -> tuple[str, str] | None:
        # `awaited` is the account the job waits for already, if any.
        if not job.connector_tools:
            return None
        connectors = self._parts.connectors()
        # An account you since made only for private chats is not there for
        # any other job.
        sets = sets_for(connectors.sets, job.private)
        offered = {tool for each in sets for tool in each.tools}
        # One you switched off since the job was saved is left out of its
        # runs, as it is out of your chats. A server that offers none of
        # those named is not connected, so its part of the job can't be done.
        there = {server_of(tool) for tool in job.connector_tools if tool in offered}
        missing = [each for each in job.connector_tools if server_of(each) not in there]
        only_private = {each.server for each in connectors.sets} - {
            each.server for each in sets
        }
        gone = [each for each in missing if server_of(each) in only_private]
        if gone:
            account = named_account(connectors.sets, server_of(gone[0]))
            return "connector_missing", ONLY_PRIVATE.format(account=account)
        if missing:
            return "connector_missing", f"it names {', '.join(missing)}, {NOT_OFFERED}"
        # A server whose tools changed refuses every call until you review
        # it, so a run would only fail at each one.
        named = {server_of(tool) for tool in job.connector_tools}
        held = sorted(named & connectors.held_back.servers())
        if held:
            review = f"lamplighter connectors review {held[0]}"
            account = named_account(connectors.sets, held[0])
            return "connector_held_back", f"{account} {HELD_BACK}: {review}"
        return await self._sign_in_refusal(job, connectors, awaited)

    async def _sign_in_refusal(
        self, job: ScheduledJob, connectors: Connectors, awaited: str | None
    ) -> tuple[str, str] | None:
        # Each sign-in must hold through the run: the job's own seconds from
        # now, or the usual ones of a job with no such limit, and one wait
        # for your yes, which its seconds do not count. Of a wait of days
        # only the first hours count, or a daily job would be refused days
        # before its sign-in ends. A run that waits longer may outlast that,
        # and a call then that finds the sign-in ended says so in its result.
        # One the service could not reach now may answer by the call, so the
        # job starts; only one that needs you stops it.
        broker = connectors.broker
        if broker is None:
            return None
        seconds = USUAL_JOB_SECONDS if job.max_seconds is None else job.max_seconds
        hours = min(job.wait_hours, SIGN_IN_WAIT_HOURS)
        wait = timedelta(seconds=seconds, hours=hours)
        servers = sorted({server_of(tool) for tool in job.connector_tools})
        for server in (each for each in servers if each in connectors.signed_in):
            made_at = await signed_in_at(connectors, server)
            if isinstance(made_at, Failure):
                # Its call may find it readable again, so the job starts,
                # unless it was found ended before.
                holds = server != awaited
            else:
                holds = await self._sign_in_holds(broker, server, made_at, wait)
            if holds:
                continue
            account = named_account(connectors.sets, server)
            return sign_in_wait_reason(server), (
                f"{account} {NEEDS_SIGN_IN} {where_to_sign_in(server)}"
            )
        return None

    async def _sign_in_holds(
        self,
        broker: CredentialBroker,
        server: str,
        made_at: datetime | None,
        wait: timedelta,
    ) -> bool:
        # A sign-in that did not hold is asked about again only once you have
        # made a new one: a job that waits looks at every tick, and each
        # question may go out to the account's provider.
        if made_at is not None and self._did_not_hold.get((server, wait)) == made_at:
            return False
        report = await broker.ensure_fresh(server, self._parts.clock.now() + wait)
        if report.state != "needs_user":
            return True
        if made_at is not None:
            self._did_not_hold[server, wait] = made_at
        return False

    async def _local_model_answers(self) -> bool | None | Failure:
        # None when no config is in use, so no model of this Mac is either.
        checks = await self._parts.local_models()
        if checks is None or isinstance(checks, Failure):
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
        notice = refusal_notice(row, reason, why)
        queued = await parts.outbox.enqueue(notice)
        if isinstance(queued, Failure):
            return queued
        return await self._move_refused(row, reason)

    async def _move_refused(self, row: OccurrenceRow, reason: str) -> Failure | None:
        return await self._parts.ledger.move(
            row.key, "refused", reason, self._now_text()
        )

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
        if isinstance(found, Repair):
            # The row stays as it is. A kill before the put settles the
            # same again at the next tick, and the inbox keeps one row.
            accepted = await parts.inbox.accept(repair_inbound(row, found))
            return accepted if isinstance(accepted, Failure) else None
        at = self._now_text()
        return await parts.ledger.move(row.key, found.state, found.reason, at)

    def _read(self, path: Path) -> bytes | None | OSError:
        # The bytes, None for a missing file, or why it could not be read,
        # which is logged once while it lasts.
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            return None
        except OSError as error:
            known = path in self._unreadable
            if not known or self._unreadable[path] != error.strerror:
                _log.warning("%s could not be read: %s.", path.name, error.strerror)
                self._unreadable[path] = error.strerror
            return error
        self._unreadable.pop(path, None)
        return data


def start_outcome(
    data: bytes | None | OSError, last_good: bytes | None | OSError, repos: CodeRepos
) -> ReadOutcome:
    """Give the jobs a start puts in force: the file's, or else its last good copy's.

    Each is None when missing, or why it could not be read. A file that
    cannot be read is not a file with no jobs: the last good copy is in
    force until it can be, and is not saved again from itself.
    """
    kept = None if isinstance(last_good, OSError) else last_good
    if isinstance(data, OSError):
        return first_reading(kept, None, repos)
    return first_reading(data, kept, repos)


def _loaded(reading: JobsReading) -> bool:
    # A version of the file is in force, and no newer version fails.
    return reading.in_force is not None and reading.problem is None


def _missing_check(row: OccurrenceRow, job: ScheduledJob) -> str | None:
    # The name of the job's check or wake test whose file was not there at
    # the claim, or None.
    if row.check_hash == MISSING_CHECK:
        return job.check
    if row.wake_hash == MISSING_CHECK:
        return job.wake_test
    return None


def code_repos(config: Config) -> CodeRepos:
    """Give the names of the repositories a job may code in, None with no `[code]`."""
    code = config.code
    return None if code is None else tuple(repo.name for repo in code.repos)


def job_settings(config: Config, row: OccurrenceRow) -> Config:
    """Give the settings a job's runs keep: the file's, with the job's own wait.

    The job is the one its row holds, as it was when the row was written,
    so a change to the jobs file never changes a run already claimed. The
    wait is in the config id, as every run setting is. The portable id
    stays the given config's. A job's run starts no sub-run: its check
    and its repairs see only the changes of the job's own session, so a
    child's change, such as a reader's press, would go unjudged.
    """
    job, _ = job_of(row)
    policy = dataclasses.replace(config.policy, approval_minutes=job.wait_hours * 60)
    sub_runs = dataclasses.replace(config.sub_runs, offered=False)
    # The job runs on the config it was given, so its runs save that
    # config's portable id, which a later run of the session is built from.
    own = config.stored_as or config_record_id(config_record(config))
    return dataclasses.replace(config, policy=policy, sub_runs=sub_runs, stored_as=own)


def job_limits(job: ScheduledJob, yours: RunLimits) -> RunLimits:
    """Give what stops one run of the job: each limit it has, else the one you set.

    A job's own limit counts also where it is the higher one, since you set
    it for that job.
    """
    steps, seconds, cost = job.max_steps, job.max_seconds, job.max_micro_dollars
    return replace(
        yours,
        steps=yours.steps if steps is None else steps,
        seconds=yours.seconds if seconds is None else seconds,
        micro_dollars=yours.micro_dollars if cost is None else cost,
    )


def job_spec(
    config: Config,
    row: OccurrenceRow,
    tooling: Tooling,
    private_tooling: Tooling,
    code_revision: str,
    session_private: bool,
    yours: RunLimits,
) -> RunSpec:
    """Give a job's run spec: its settings, its check, and the private tools if private.

    `yours` are the limits you set for any run, which hold where the job
    has none of its own.

    It is private when the job is, or when the session has become private,
    as when you attach to it with --private. The hashes of the check and
    the wake test are the ones its row kept at the claim, never the files'
    now, so every run of the occurrence is judged by the same scripts. A
    call it holds while you keep all work on this Mac is given up once
    the occurrence's time to catch up ends. Its runs have the tool that
    says how the job went.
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
    settings = job_settings(config, row)
    check = _check_of(row, job)
    spec = job_run_spec(
        run_spec(settings, each, code_revision, private, check, MAX_REPAIRS)
    )
    lapses_at = catch_up_ends(row.due_at, job.catch_up_hours)
    spec = held_to(spec, job_limits(job, yours))
    return dataclasses.replace(spec, wake=_wake_of(row, job), hold_lapses_at=lapses_at)


def _wake_of(row: OccurrenceRow, job: ScheduledJob) -> CheckRef | WakePages | None:
    # A job has a wake test or pages, never both. A row whose wake test was
    # missing is refused before its run starts, as one whose check was
    # missing is.
    if job.wake_on_change is not None:
        return WakePages(job.wake_on_change, row.job_hash)
    if job.wake_test is None or row.wake_hash in (None, MISSING_CHECK):
        return None
    return CheckRef(job.wake_test, row.wake_hash)


def _check_of(row: OccurrenceRow, job: ScheduledJob) -> CheckRef:
    # A row whose check was missing is refused before the job's run starts,
    # so only your replies to its notice run in its session, and they are
    # judged by the claim check whatever the spec says. A row from before
    # checks names the claim check.
    if job.check == CLAIMS or row.check_hash is None or row.check_hash == MISSING_CHECK:
        return CLAIMS_REF
    return CheckRef(job.check, row.check_hash)
