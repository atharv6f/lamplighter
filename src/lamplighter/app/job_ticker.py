"""The jobs at each tick: claim what is due, start and settle runs.

The order is the one that makes a kill at any point safe: the tick's rows
are written before any run starts, a run starts from an inbox row the inbox
keeps once, and settling reads only what is saved.
"""

import dataclasses
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence, Set
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

from lamplighter.app.chat import Connectors, Tooling, run_spec
from lamplighter.app.check_hashes import check_hashes, file_bytes
from lamplighter.app.config import Config
from lamplighter.app.config_record import config_record
from lamplighter.app.look_keeper import LookKeeper, LookParts
from lamplighter.app.saved_jobs import set_up_jobs
from lamplighter.app.sign_in_state import signed_in_at
from lamplighter.core import (
    CLAIMS_REF,
    MAX_REPAIRS,
    NO_CONFIG_REASON,
    NO_CONFIG_WHY,
    JobStores,
    MailLook,
    MailPlace,
    Repair,
    RunLimits,
    RunSpec,
    WakePages,
    ask_health,
    came_before,
    catch_up_ends,
    held_to,
    job_ask,
    job_inbound,
    job_of,
    job_run_spec,
    mail_plan,
    named_account,
    narrowed_sets,
    refusal_notice,
    rehearsal_row,
    repair_inbound,
    run_is_open,
    server_of,
    sets_for,
    settle,
    tick,
    told_before,
)
from lamplighter.core.follow_up import AskingStores, let_go_of_the_copy
from lamplighter.core.job_kept import row_kept_here
from lamplighter.core.job_runs import Settled
from lamplighter.core.job_settings import CodeRepos, model_problem, repo_problem
from lamplighter.core.job_state import job_state
from lamplighter.core.look_ending import look_run_spec
from lamplighter.core.look_result import CALLED_OFF
from lamplighter.core.occurrence_facts import facts_of
from lamplighter.core.reply_places import row_that_reaches_you
from lamplighter.core.run_spec import LookRules
from lamplighter.core.session_model import with_chat_model
from lamplighter.ports import (
    CLAIMS,
    JOBS_CHANNEL,
    MISSING_CHECK,
    MODEL_HEALTH_SECONDS,
    SIGN_IN_NEEDED,
    ArtifactLibrary,
    CameBefore,
    CheckRef,
    Clock,
    CredentialBroker,
    Event,
    EventLog,
    Failure,
    FindingStore,
    HealthCheck,
    Inbound,
    Inbox,
    JobLedger,
    JobStore,
    ModelProfile,
    OccurrenceRow,
    Outbox,
    ScheduledJob,
    WorkspaceInfo,
    awaited_account,
    config_record_id,
    job_notice_out_id,
    job_with_id,
    sign_in_wait_reason,
    told_text,
    utc_text,
    where_to_review,
    where_to_sign_in,
)
from lamplighter.ports.job_ledger import UNSETTLED

# The words of each refusal's notice, after "not run, because".
LOCAL_MODEL_DOWN = "the local model is not answering"
NOT_OFFERED = "which no connected app offers now: see Connections in the app"
# The most of a wait for your yes that a sign-in must hold through.
SIGN_IN_WAIT_HOURS = 12
# How long a job's run is taken to need, to judge a sign-in by, where the job
# has no limit on its time.
USUAL_JOB_SECONDS = 3_600
NEEDS_SIGN_IN = "needs you to sign in again"
HELD_BACK = "is held back until you review it"
ONLY_KEPT = (
    "you use {account} only with a model on this Mac now. Give the job another"
    " account, or use that one in more chats"
)
CHECK_MISSING = "its check {check} is not in the checks folder, or cannot be read"
SKILL_MISSING = "its skill {skill} is not in use. Put it back, or change the job"
SKILL_KEPT_HERE = (
    "its skill {skill} can be used only by models on this Mac. Allow other models on"
    " the skill's page, or change the job"
)
CHANGE_THE_JOB = "{problem}. Put it back, or change the job"
# Every reason a job is refused before it starts, each told by its own notice.
REFUSAL_REASONS = (
    "check_missing",
    "skill_missing",
    "repo_missing",
    "model_missing",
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


async def _no_mail(could_start: Set[str]) -> Mapping[MailPlace, MailLook]:
    del could_start
    return {}


@dataclass(frozen=True)
class JobParts:
    """What the jobs are read from, written to and started through.

    `folder` is the store's, which holds the checks folder. `saved` keeps the
    jobs, `artifacts` has what they keep up to date, `findings` what the looks of
    the checks among them found, and `repos` are the repositories a job may code in.
    `local_models(own_model)` gives the health checks of the models that a run
    kept on this Mac may call on the config in use, one of which it needs, or
    None when no config is in use. `own_model` is the job's own, or None for
    your main one. `skills(kept_here)` gives the names of the skills of the
    config in use that a run kept on this Mac can load, or any other run, and
    `profiles()` its models, each None when there is none.
    `wake` wakes the workers and
    the sender once a tick has put work in. `rehearse(row, before)` puts the
    rehearsal of an occurrence whose run starts, when one is wanted, with what
    the run is told of the job's past. `connectors`
    gives the connectors the service's chats hold now, none until its
    tools are built. `workspaces()` lists every copy, discarded ones too,
    none while coding is off, for the copy a coding job asks for. `paused()`
    says whether you have all work paused, read at each tick. `mail(could_start)`
    gives what the watch of your email found in each account since its mark. The
    mail of a job among `could_start` is given only when a run of it would start.
    `starts_here(model)` says whether a job with this model of its own, or
    None for your main one, starts on a model on this Mac now. `phone_paired()`
    says whether a phone is there to get a reply.
    """

    folder: Path
    saved: JobStore
    ledger: JobLedger
    inbox: Inbox
    outbox: Outbox
    log: EventLog
    artifacts: ArtifactLibrary
    clock: Clock
    findings: FindingStore
    repos: CodeRepos
    local_models: Callable[
        [str | None], Awaitable[Mapping[str, HealthCheck] | None | Failure]
    ]
    starts_here: Callable[[str | None], Awaitable[bool | Failure]]
    phone_paired: Callable[[], bool]
    skills: Callable[[bool], Awaitable[frozenset[str] | None | Failure]]
    profiles: Callable[[], Awaitable[Mapping[str, ModelProfile] | None | Failure]]
    wake: Callable[[], None]
    rehearse: Callable[[OccurrenceRow, CameBefore | None], Awaitable[Failure | None]]
    connectors: Callable[[], Connectors] = Connectors
    workspaces: Callable[[], Awaitable[tuple[WorkspaceInfo, ...] | Failure]] = (
        _no_workspaces
    )
    paused: Callable[[], bool] = _never_paused
    mail: Callable[[Set[str]], Awaitable[Mapping[MailPlace, MailLook] | Failure]] = (
        _no_mail
    )


class JobTicker:
    """Runs the jobs part of each tick.

    Callers can rely on this:

    - While all work is paused, no due time is claimed and no job is
      started, as while the Mac sleeps. After it, each job is caught up as
      after a sleep. A run that ended is still settled.
    - A `Failure` from a store is returned, and nothing after it in the
      tick is done.
    """

    def __init__(self, parts: JobParts) -> None:
        """Start with nothing read: each tick reads the jobs as they are saved."""
        self._parts = parts
        self._looks = LookKeeper(
            LookParts(parts.saved, parts.findings, parts.ledger, parts.log, parts.clock)
        )
        # Why each check that cannot be read could not be, until it can.
        self._unreadable: dict[Path, str | None] = {}
        # The accounts whose sign-in the last tick found ended, for a job
        # that is due and waits to start.
        self.awaited_accounts: frozenset[str] = frozenset()
        # Whether each model on this Mac that was asked in this tick answered.
        self._models_up: dict[str, bool] = {}
        # When the sign-in was made that did not hold for this long, by its
        # server, so its provider is not asked again at each tick.
        self._did_not_hold: dict[tuple[str, timedelta], datetime] = {}

    async def tick(self) -> Failure | None:
        """Write the tick's rows, then start and settle each open row."""
        self._models_up = {}
        failed = None if self._parts.paused() else await self._record()
        if failed is None:
            failed = await self._start_and_settle()
        self._parts.wake()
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

    async def _record(self) -> Failure | None:
        jobs = await set_up_jobs(self._parts.saved)
        if isinstance(jobs, Failure):
            return jobs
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
        marks = await ledger.mail_marks()
        if isinstance(marks, Failure):
            return marks
        now = self._parts.clock.now()
        # A check that cannot be read is logged once while it lasts.
        hashes = check_hashes(self._parts.folder, jobs, self._read)
        skipped = {(skip.job_id, skip.due_at) for skip in skips}
        plan = tick(jobs, horizons, newest, now, open_jobs, hashes, skipped)
        # A job that a time starts now takes its new email up after that run.
        busy = open_jobs | {row.job_id for row in plan.rows if row.state == "running"}
        newest = {**newest, **{row.job_id: row.due_at for row in plan.rows}}
        looks = await self._parts.mail({job.id for job in jobs} - busy)
        if isinstance(looks, Failure):
            return looks
        owed = await self._looks.owed(jobs)
        if isinstance(owed, Failure):
            return owed
        mail = mail_plan(jobs, marks, looks, now, busy, newest, hashes, owed)
        paired = self._parts.phone_paired()
        found = [row_that_reaches_you(r, paired) for r in (*plan.rows, *mail.rows)]
        rows = [await self._kept_or_not(row) for row in found]
        failed = next((row for row in rows if isinstance(row, Failure)), None)
        if failed is not None:
            return failed
        kept = [row for row in rows if isinstance(row, OccurrenceRow)]
        return await ledger.record_tick(kept, plan.horizons, plan.removed, mail.marks)

    async def _kept_or_not(self, row: OccurrenceRow) -> OccurrenceRow | Failure:
        here = await self._parts.starts_here(job_of(row).model)
        return here if isinstance(here, Failure) else row_kept_here(row, here)

    async def why_not_now(self, job: ScheduledJob) -> tuple[str, str] | None | Failure:
        """Give why a run of the job could not start now, as a reason and its words."""
        hashes = check_hashes(self._parts.folder, (job,), file_bytes)
        now = self._parts.clock.now()
        row = facts_of(job, hashes, now).claimed(now, "on_time")
        return await self._refusal(row, job)

    async def rehearsal_row(self, key: str) -> OccurrenceRow | None | Failure:
        """Give the row of a rehearsal you asked for, of the job as it is now.

        None once its job is gone.
        """
        jobs = await set_up_jobs(self._parts.saved)
        if isinstance(jobs, Failure):
            return jobs
        hashes = check_hashes(self._parts.folder, jobs, file_bytes)
        row = rehearsal_row(key, jobs, hashes)
        return None if row is None else await self._kept_or_not(row)

    async def _open_jobs(self) -> set[str] | Failure:
        unsettled = await self._parts.ledger.unsettled()
        if isinstance(unsettled, Failure):
            return unsettled
        found: set[str] = set()
        for row in unsettled:
            events = await self._parts.log.read(row.session_id or "", 0)
            if isinstance(events, Failure):
                return events
            # A check's next look waits for this one's row to be settled too: only
            # then is it known whether it owes the email it was to read.
            if run_is_open(events) or job_of(row).watch is not None:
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
        job = job_of(row)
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
        if awaited_account(row) is not None:
            called_off = await self._called_off(row)
            if isinstance(called_off, Failure):
                return called_off
            if called_off:
                # You need no notice of what you did yourself.
                return await self._move_refused(row, CALLED_OFF)
        if refusal is not None:
            return await self._wait_or_refuse(row, job, *refusal)
        return await self._put_in(row, job)

    async def _called_off(self, row: OccurrenceRow) -> bool | Failure:
        # Whether you paused, ended or removed the job while it waited, so it
        # never starts. A run you started by hand runs a paused job too. A job
        # whose last day has passed meanwhile was not called off: this time
        # was due before. The jobs are read again, as you may have changed
        # this one while an account's provider was asked about the sign-in.
        jobs = await set_up_jobs(self._parts.saved)
        if isinstance(jobs, Failure):
            return jobs
        job = job_with_id(jobs, row.job_id)
        if job is None:
            return True
        if row.mode == "by_hand":
            return False
        paused = job_state(job, self._parts.clock.now()) == "paused"
        return paused or job.ended_at is not None

    async def _keep_job_here(self, row: OccurrenceRow) -> Failure | None:
        # A job you gave a model elsewhere while this run waited goes on there.
        # The run is kept all the same, and no later one is told of it.
        jobs = await set_up_jobs(self._parts.saved)
        if isinstance(jobs, Failure):
            return jobs
        job = job_with_id(jobs, row.job_id)
        if job is not None and job.model is not None:
            here = await self._parts.starts_here(job.model)
            if isinstance(here, Failure):
                return here
            if not here:
                return None
        return await self._parts.saved.keep_here(row.job_id, row.claimed_at)

    async def _put_in(self, row: OccurrenceRow, job: ScheduledJob) -> Failure | None:
        parts = self._parts
        before = await self._came_before(row, job)
        if isinstance(before, Failure):
            return before
        if job.code is not None:
            stores = AskingStores(parts.log, parts.inbox, parts.ledger, parts.clock)
            freed = await let_go_of_the_copy(row, stores)
            if freed is not None:
                return freed
        if job.kept_here:
            # Before the run can write anything. A kill here does it again at the
            # next tick.
            kept = await self._keep_job_here(row)
            if kept is not None:
                return kept
        if job.watch is None:
            # The rehearsal goes in before the brief, so a kill between them
            # puts it again with the brief at the next tick.
            rehearsed = await parts.rehearse(row, before)
            if rehearsed is not None:
                return rehearsed
        brief = await self._brief(self._as_it_starts(row), job, before)
        if isinstance(brief, Failure):
            return brief
        accepted = await parts.inbox.accept(brief)
        if isinstance(accepted, Failure) or row.state == "running":
            return accepted if isinstance(accepted, Failure) else None
        # It waited for a sign-in until now. A kill before this move leaves
        # it shown as waiting until its run's first turn settles it.
        return await parts.ledger.move(row.key, "running", None, self._now_text())

    async def _came_before(
        self, row: OccurrenceRow, job: ScheduledJob
    ) -> CameBefore | None | Failure:
        # What the run is told of the past: a look's is what its check found.
        if job.watch is not None:
            return await self._looks.before(job)
        parts = self._parts
        stores = JobStores(parts.saved, parts.ledger, parts.log, parts.artifacts)
        return await came_before(row, stores)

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

    async def _brief(
        self, row: OccurrenceRow, job: ScheduledJob, before: CameBefore | None
    ) -> Inbound | Failure:
        # A coding job's brief asks for the job's copy, which the list of
        # copies gives the generation of.
        if job.code is None:
            return job_inbound(row, None, before)
        workspaces = await self._parts.workspaces()
        if isinstance(workspaces, Failure):
            return workspaces
        return job_inbound(row, job_ask(job, workspaces), before)

    async def _refusal(
        self, row: OccurrenceRow, job: ScheduledJob
    ) -> tuple[str, str] | Failure | None:
        # The reason a job may not start now, and the words that say why. A
        # missing check, skill, repository or model is said first: it stays
        # missing however long you wait, while the local model or a connector
        # may come back.
        missing = _missing_check(row, job)
        if missing is not None:
            return "check_missing", CHECK_MISSING.format(check=missing)
        return (
            await self._skill_refusal(job)
            or await self._settings_refusal(job)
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
        names = await self._parts.skills(job.kept_here)
        if isinstance(names, Failure):
            return names
        if names is None:
            return NO_CONFIG_REASON, NO_CONFIG_WHY
        if job.skill in names:
            return None
        here = await self._parts.skills(True)
        if isinstance(here, frozenset) and job.skill in here:
            return "skill_missing", SKILL_KEPT_HERE.format(skill=job.skill)
        return "skill_missing", SKILL_MISSING.format(skill=job.skill)

    async def _settings_refusal(
        self, job: ScheduledJob
    ) -> tuple[str, str] | Failure | None:
        # A repository or a model the job names may have left your settings
        # since. It is never run on another in its place without a word.
        problem = repo_problem(job, self._parts.repos)
        if problem is not None:
            return "repo_missing", CHANGE_THE_JOB.format(problem=problem)
        if job.model is None:
            return None
        profiles = await self._parts.profiles()
        if isinstance(profiles, Failure):
            return profiles
        if profiles is None:
            return NO_CONFIG_REASON, NO_CONFIG_WHY
        problem = model_problem(job, profiles)
        if problem is None:
            return None
        return "model_missing", CHANGE_THE_JOB.format(problem=problem)

    async def _model_refusal(
        self, job: ScheduledJob
    ) -> tuple[str, str] | Failure | None:
        if not job.kept_here:
            # Which of its models is up, its run finds out, and says so.
            return None
        answers = await self._local_model_answers(job.model)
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
        # An account you since made only for a model on this Mac is not there for
        # any other job.
        sets = sets_for(connectors.sets, job.kept_here)
        offered = {tool for each in sets for tool in each.tools}
        # One you switched off since the job was saved is left out of its
        # runs, as it is out of your chats. A server that offers none of
        # those named is not connected, so its part of the job can't be done.
        there = {server_of(tool) for tool in job.connector_tools if tool in offered}
        missing = [each for each in job.connector_tools if server_of(each) not in there]
        only_kept = {each.server for each in connectors.sets} - {
            each.server for each in sets
        }
        gone = [each for each in missing if server_of(each) in only_kept]
        if gone:
            account = named_account(connectors.sets, server_of(gone[0]))
            return "connector_missing", ONLY_KEPT.format(account=account)
        if missing:
            return "connector_missing", f"it names {', '.join(missing)}, {NOT_OFFERED}"
        # A server whose tools changed refuses every call until you review
        # it, so a run would only fail at each one.
        named = {server_of(tool) for tool in job.connector_tools}
        held = sorted(named & connectors.held_back.servers())
        if held:
            review = where_to_review(held[0])
            account = named_account(connectors.sets, held[0])
            return "connector_held_back", f"{account} {HELD_BACK} {review}"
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

    async def _local_model_answers(
        self, own_model: str | None
    ) -> bool | None | Failure:
        # None when no config is in use, so no model of this Mac is either.
        # Another model that is up is no help: the run would not call it.
        checks = await self._parts.local_models(own_model)
        if checks is None or isinstance(checks, Failure):
            return checks
        # Asked at once. A tick that takes too long is taken for the Mac
        # waking up, so jobs that start in one tick share each model's wait.
        new = [name for name in checks if name not in self._models_up]
        told = await ask_health(checks, new, MODEL_HEALTH_SECONDS)
        self._models_up |= {name: down is None for name, down in told.items()}
        return any(self._models_up[name] for name in checks)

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
        if job_of(row).watch is not None:
            # A check says only that it can't look, after more than one time.
            return await self._look_ended(row, Settled("refused", reason), ())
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
            repair = repair_inbound(row, found, told_before(events))
            accepted = await parts.inbox.accept(repair)
            return accepted if isinstance(accepted, Failure) else None
        if job_of(row).watch is not None and found.state not in UNSETTLED:
            return await self._look_ended(row, found, events)
        at = self._now_text()
        return await parts.ledger.move(row.key, found.state, found.reason, at)

    async def _look_ended(
        self, row: OccurrenceRow, ended: Settled, events: Sequence[Event]
    ) -> Failure | None:
        # What it found is kept before the row is settled, so a kill between them
        # keeps it again, under the same ids.
        failed = await self._looks.keep(row, ended, events)
        if failed is not None:
            return failed
        at = self._now_text()
        return await self._parts.ledger.move(row.key, ended.state, ended.reason, at)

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
    so a change to the job never changes a run already claimed. The
    wait is in the config id, as every run setting is. The portable id
    stays the given config's. A job's run starts no sub-run: its check
    and its repairs see only the changes of the job's own session, so a
    child's change, such as a reader's press, would go unjudged.
    """
    job = job_of(row)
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
    kept_tooling: Tooling,
    code_revision: str,
    session_kept: bool,
    yours: RunLimits,
) -> RunSpec:
    """Give a job's run spec: its settings and check, and a kept run's own tools.

    `yours` are the limits you set for any run, which hold where the job
    has none of its own.

    It is kept here when the job is, or when the session is by now, as
    when a chat's run in it started on a model on this Mac. The hashes of the check and
    the wake test are the ones its row kept at the claim, never the files'
    now, so every run of the occurrence is judged by the same scripts. A
    call it holds while you keep all work on this Mac is given up once
    the occurrence's time to catch up ends. Its runs have the tool that
    says how the job went, and the one that asks for an app it needs.
    """
    job = job_of(row)
    kept_here = job.kept_here or session_kept
    each = kept_tooling if kept_here else tooling
    # A job runs with no one watching, so it is granted only the connector
    # tools it names, with their sets loaded from the start: it never has
    # the chat's whole grant, nor a load to make.
    sets = narrowed_sets(each.connectors.sets, job.connector_tools)
    granted = Connectors(sets=sets, preloaded=tuple(one.name for one in sets))
    each = dataclasses.replace(each, connectors=granted)
    check = _check_of(row, job)
    settings = job_settings(config, row)
    spec = job_run_spec(
        run_spec(settings, each, code_revision, kept_here, check, MAX_REPAIRS)
    )
    if job.watch is not None:
        topics = tuple(topic.about for topic in job.watch.tells)
        spec = look_run_spec(spec, LookRules(topics, job.wake_on_change or ()))
    spec = with_chat_model(spec, job.model)
    lapses_at = catch_up_ends(row.due_at, job.catch_up_hours)
    spec = held_to(spec, job_limits(job, yours))
    return dataclasses.replace(
        spec,
        wake=_wake_of(row, job),
        hold_lapses_at=lapses_at,
        go_without=job.without,
        own_job_sent_out=None if job.sent_out_at is None else (job.id, job.sent_out_at),
        started_by_mail=bool(row.mail),
    )


def _wake_of(row: OccurrenceRow, job: ScheduledJob) -> CheckRef | WakePages | None:
    # A job has a wake test or pages, never both. A row whose wake test was
    # missing is refused before its run starts, as one whose check was
    # missing is.
    if job.wake_on_change is not None:
        return WakePages(job.wake_on_change, told_text(job), job.skill)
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
