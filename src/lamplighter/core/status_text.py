"""The service's status, as lines of text, from what is saved and what it is doing."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from lamplighter.core.harness_texts import dollars
from lamplighter.core.progress_text import open_run_id, steps_in
from lamplighter.core.rehearsals import rehearsed_key
from lamplighter.core.run_view import RunView, view_of
from lamplighter.core.schedule import next_after
from lamplighter.core.session_privacy import session_is_private
from lamplighter.core.shown_time import clock_time, day_and_time, time_seen_on
from lamplighter.ports import RUN_STARTED, USER_MESSAGE, Event, JobsFile

SAFE_LINE = "Safe mode: the service crashed again and again."
IDLE_LINE = "Nothing is running."
NOT_COUNTED_LINE = (
    "The workspaces no open run is working in have not been counted since the start."
)
NO_TELEGRAM_LINE = "Telegram: not set up."
NO_HEARTBEAT_LINE = "Heartbeat: not set up."
# Set up, but no ping got through, as with a wrong key: Healthchecks.io
# never alerts for a check that was never pinged, so this says it.
NO_PING_YET_LINE = "Heartbeat: no ping has got through yet."
# A private job's id and the jobs file's line may say what the job is
# about, so neither goes off this Mac.
PRIVATE_JOB = "a private job"
JOBS_PROBLEM_LINE = "jobs.toml has a problem."
# How many of the next occurrences the status names.
NEXT_SHOWN = 3


@dataclass(frozen=True, slots=True)
class JobName:
    """The job a session runs, whether it is private, and whether it rehearses it.

    A rehearsal runs a job's brief on a candidate config, beside the job's
    own run, and sends nothing.
    """

    job_id: str
    private: bool
    rehearsal: bool = False


@dataclass(frozen=True, slots=True)
class Working:
    """A session a lane's worker carries on: its run's step and when it began."""

    session_id: str
    step: int
    since: str
    job: JobName | None = None


@dataclass(frozen=True, slots=True)
class Asking:
    """A question waiting for your answer: its tool, session, closing time and id.

    `question` is the `approval_id` the question was saved with.
    """

    tool: str
    session_id: str
    closes_at: str
    question: str
    job: JobName | None = None


@dataclass(frozen=True, slots=True)
class NextJob:
    """A job's next occurrence."""

    job: JobName
    at: datetime


@dataclass(frozen=True, slots=True)
class Health:
    """A program the service watches, and since when it has not answered, if so."""

    name: str
    down_since: datetime | None


@dataclass(frozen=True, slots=True)
class StatusFacts:
    """Everything the status says, gathered at one moment.

    Times are in the saved time form or aware datetimes, and are shown in
    `zone`. `telegram_stopped` is why the Telegram channel stopped, if it
    did, and `telegram_set_up` is False when the service has no Telegram
    channel at all. `telegram_taken_since` is the time, in the saved time
    form, since which another program reads the bot's messages.
    `from_others` counts the messages from anyone but you since the start.
    `last_ping` is the last heartbeat ping that got through, and
    `heartbeat_set_up` is False when there is no ping URL. `next_jobs` are
    the next occurrences, soonest first, and `jobs_problem` the jobs file's
    line while a version of it fails. `leaves_mac` says the status goes to
    a channel off this Mac, which names no private job. `working` has the
    run each lane is carrying on, the chat lane's first. `unused_copies`
    counts the ready copies no open run held when the service started,
    or is None until they are counted. `counted_day` is the day the
    spend, the runs and `unpriced_calls`, today's model calls with no
    price, were counted for, and `counted_zone` the zone whose midnight
    starts it: the clock may pass midnight while the rest is read. The
    text leaves the unpriced calls out, since a sum in dollars cannot hold
    them. `kept_messages` counts the messages taken and kept for later,
    which only safe mode counts. `paused_since` is when you paused all work
    but the chats, in the saved time form, or None while it is not paused.
    """

    now: datetime
    zone: ZoneInfo
    safe_mode: bool
    up_since: datetime
    working: tuple[Working, ...]
    asking: tuple[Asking, ...]
    spent_micro_dollars: int
    cap_micro_dollars: int | None
    counted_day: str
    counted_zone: str
    runs: int
    cap_runs: int | None
    unpriced_calls: int
    telegram_set_up: bool
    telegram_stopped: str | None
    telegram_taken_since: str | None
    from_others: int
    heartbeat_set_up: bool
    last_ping: datetime | None
    health: tuple[Health, ...]
    next_jobs: tuple[NextJob, ...] = ()
    jobs_problem: str | None = None
    leaves_mac: bool = False
    unused_copies: int | None = 0
    kept_messages: int = 0
    paused_since: str | None = None


def status_text(facts: StatusFacts) -> str:
    """Give the status, one line for each thing it has to say."""
    lines = [SAFE_LINE] if facts.safe_mode else []
    up = day_and_time(facts.up_since, facts.zone)
    lines.append(f"Up since {up} ({_duration(facts.up_since, facts.now)}).")
    if facts.paused_since is not None:
        paused = day_and_time(datetime.fromisoformat(facts.paused_since), facts.zone)
        lines.append(f"You paused all work but your chats, since {paused}.")
    if not facts.working:
        lines.append(IDLE_LINE)
    for working in facts.working:
        since = datetime.fromisoformat(working.since)
        name = _named(working.session_id, working.job, facts.leaves_mac)
        lines.append(
            f"Working: {name}, step {working.step}, for {_duration(since, facts.now)}."
        )
    for asked in facts.asking:
        # A question can wait for days, so its day is said when it is not today.
        today = facts.now.astimezone(facts.zone).date()
        closes = time_seen_on(
            today, datetime.fromisoformat(asked.closes_at), facts.zone
        )
        name = _named(asked.session_id, asked.job, facts.leaves_mac)
        lines.append(
            f"Waiting for your answer: {asked.tool} in {name}, closes {closes}."
        )
    lines.extend(_jobs(facts))
    if facts.unused_copies is None:
        lines.append(NOT_COUNTED_LINE)
    elif facts.unused_copies:
        lines.append(_unused(facts.unused_copies))
    lines.append(
        f"Today ({facts.counted_zone}): {_spent_today(facts)}, {_runs_today(facts)}."
    )
    lines.extend(_watched(facts))
    lines.extend(_telegram(facts))
    return "\n".join(lines)


def _spent_today(facts: StatusFacts) -> str:
    spent = f"${dollars(facts.spent_micro_dollars)}"
    cap = facts.cap_micro_dollars
    return spent if cap is None else f"{spent} of ${dollars(cap)}"


def _runs_today(facts: StatusFacts) -> str:
    if facts.cap_runs is not None:
        return f"{facts.runs} of {facts.cap_runs} runs"
    return "1 run" if facts.runs == 1 else f"{facts.runs} runs"


def _unused(count: int) -> str:
    # Counted once, at the start, so the line says so. A copy waits there
    # between its session's messages, so the line names no problem.
    if count == 1:
        copies, them = "1 workspace", "it"
    else:
        copies, them = f"{count} workspaces", "them"
    return (
        f"At the start, no open run was working in {copies}."
        f" lamplighter code list shows {them}."
    )


def _watched(facts: StatusFacts) -> list[str]:
    # The heartbeat, and each program the service watches.
    lines: list[str] = []
    if not facts.heartbeat_set_up:
        lines.append(NO_HEARTBEAT_LINE)
    elif facts.last_ping is None:
        lines.append(NO_PING_YET_LINE)
    else:
        ping = clock_time(facts.last_ping, facts.zone)
        lines.append(f"Heartbeat: last ping {ping}.")
    if facts.health:
        lines.append(
            " ".join(_answering(health, facts.zone) for health in facts.health)
        )
    return lines


def _answering(health: Health, zone: ZoneInfo) -> str:
    if health.down_since is None:
        return f"{health.name}: answering."
    since = clock_time(health.down_since, zone)
    return f"{health.name}: not answering since {since}."


def _jobs(facts: StatusFacts) -> list[str]:
    lines: list[str] = []
    if facts.next_jobs:
        shown = [
            f"{_job_named(next_.job, facts.leaves_mac)} at"
            f" {clock_time(next_.at, facts.zone)}"
            f" {next_.at.astimezone(facts.zone):%a}"
            for next_ in facts.next_jobs
        ]
        lines.append(f"Next: {', '.join(shown)}.")
    if facts.jobs_problem is not None:
        lines.append(JOBS_PROBLEM_LINE if facts.leaves_mac else facts.jobs_problem)
    return lines


def next_jobs(jobs: JobsFile | None, now: datetime) -> tuple[NextJob, ...]:
    """Give the next occurrences of the enabled jobs, soonest first, a few at most.

    A tie is broken by the job's id, so the same file gives the same line.
    """
    if jobs is None:
        return ()
    found: list[NextJob] = []
    for job in jobs.jobs:
        at = next_after(job, jobs.zone, now) if job.enabled else None
        if at is not None:
            found.append(NextJob(JobName(job.id, job.private), at))
    found.sort(key=lambda next_: (next_.at, next_.job.job_id))
    return tuple(found[:NEXT_SHOWN])


def _named(session_id: str, job: JobName | None, leaves_mac: bool) -> str:
    return session_id[:8] if job is None else _job_named(job, leaves_mac)


def _job_named(job: JobName, leaves_mac: bool) -> str:
    if job.private and leaves_mac:
        return PRIVATE_JOB
    # No private job is rehearsed, so a rehearsal is always named.
    return f"a rehearsal of job {job.job_id}" if job.rehearsal else f"job {job.job_id}"


def _telegram(facts: StatusFacts) -> list[str]:
    if not facts.telegram_set_up:
        return [NO_TELEGRAM_LINE]
    lines: list[str] = []
    if facts.from_others:
        lines.append(
            f"Messages from others dropped since the start: {facts.from_others}."
        )
    if facts.telegram_taken_since is not None:
        since = datetime.fromisoformat(facts.telegram_taken_since)
        lines.append(
            "Telegram: another program is reading this bot's messages since"
            f" {clock_time(since, facts.zone)}."
        )
    if facts.telegram_stopped is not None:
        lines.append(f"Telegram: stopped, {facts.telegram_stopped}")
    return lines


def working_of(session_id: str, events: Sequence[Event]) -> Working | None:
    """Give the session's open run as the status shows it, or None with none open."""
    run_id = open_run_id(events)
    if run_id is None:
        return None
    run = [event for event in events if event.run_id == run_id]
    started = [event.at for event in run if event.type == RUN_STARTED]
    steps = steps_in(run)
    since = started[0] if started else run[0].at
    return Working(session_id, steps, since, job_name_of(events))


def asking_of(session_id: str, events: Sequence[Event]) -> Asking | None:
    """Give the question the session's open run waits on, or None."""
    view = view_of(events)
    if not isinstance(view, RunView):
        return None
    for call in view.open_calls:
        request = call.request
        if request is not None and not request.closed:
            job = job_name_of(events)
            return Asking(
                call.call.name, session_id, request.expires_at, request.approval_id, job
            )
    return None


def job_name_of(events: Sequence[Event]) -> JobName | None:
    """Give the job a session runs, from its first message, or None for no job's."""
    first = next((event for event in events if event.type == USER_MESSAGE), None)
    job_id = None if first is None else first.payload.get("job_id")
    if not isinstance(job_id, str):
        return None
    rehearsal = rehearsed_key(events) is not None
    return JobName(job_id, session_is_private(events), rehearsal)


def _duration(start: datetime, end: datetime) -> str:
    # Rounded down to the minute, as the stamp line of a reply is.
    hours, minutes = divmod(max(0, int((end - start).total_seconds())) // 60, 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"
