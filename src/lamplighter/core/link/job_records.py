"""A job as the owner link gives it, and the mark of the jobs. Pure.

A saved job already holds every fact. These functions only put them in
the contract's records, so each read builds a job the same way.
"""

import hashlib
from collections.abc import Sequence
from datetime import datetime

from lamplighter.core.job_state import JobState, job_state
from lamplighter.core.link.marked_text import marked, marked_up_to_limit
from lamplighter.core.schedule import next_after
from lamplighter.ports import (
    WEEKDAYS,
    AtTimes,
    Every,
    Finding,
    JobLayout,
    JobSkip,
    JsonObject,
    Once,
    OnEmail,
    SavedFinding,
    SavedJob,
    ScheduledJob,
    SendLine,
    Standing,
    Start,
    Watch,
    canonical_json,
    check_id_of_tests,
    job_hash,
    job_json,
    layout_from_fields,
    layout_problem,
    told_text,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_wire import to_wire

# How many of the things a check found are given: more than come due at one time.
MOST_FOUND = 5


def job_record(
    saved: SavedJob,
    wake_script: str | None,
    now: datetime,
    found: Sequence[SavedFinding] = (),
) -> records.Job:
    """Give a job as the link shows it, with its next due time after `now`.

    `wake_script` is the text of the job's wake test, which its first look
    runs, or None when it has none. `found` is what a check found, the newest
    first. A job that is paused or over is due
    never, so its `next_due` is None.
    """
    job = saved.job
    state, due = job_state(job, now), next_after(job, now)
    told = _told(job)
    # The four older fields hold a job's one start. One that starts in several
    # ways has none of them, and nor has one that new email starts: only `starts`
    # says how.
    only = job.starts[0] if len(job.starts) == 1 else None
    at_times = only if isinstance(only, AtTimes) else None
    return records.Job(
        id=job.id,
        job_hash=job_hash(job_json(job)),
        name=job.name,
        brief=_words(told_text(job), job),
        told=told,
        starts=tuple(map(_start, job.starts)),
        times=None if at_times is None else at_times.times,
        # Every day is said by no list, as the contract asks.
        days=None if at_times is None or at_times.days == WEEKDAYS else at_times.days,
        every_minutes=only.minutes if isinstance(only, Every) else None,
        once=only.at if isinstance(only, Once) else None,
        zone=job.zone,
        reply_place="mac" if job.channel == "terminal" else "phone",
        kept_here=job.kept_here,
        read_outside=job.outside,
        catch_up_hours=job.catch_up_hours,
        wait_hours=job.wait_hours,
        limits=records.JobLimits(
            steps=job.max_steps, seconds=job.max_seconds, cost=job.max_micro_dollars
        ),
        enabled=state == "on",
        # A pause whose day has come is over, and is no news.
        paused_until=job.paused_until if state == "paused" else None,
        until=None
        if job.until is None
        else records.JobUntil(date=job.until.date, words=job.until.words),
        ended_at=job.ended_at,
        model=job.model,
        standing=None if saved.standing is None else _standing(saved.standing),
        # A coding job is judged by its repository's tests.
        check=job.check if job.code is None else check_id_of_tests(job.code),
        first_look=_first_look(job, wake_script),
        connector_tools=job.connector_tools,
        sends=tuple(map(_send, job.sends)) or None,
        repo=job.code,
        base=job.base,
        mode=job.permission_mode,
        telling=job.telling,
        skill=job.skill,
        from_chat=job.from_chat,
        keeps=job.keeps,
        layout=None if job.layout is None else layout_record(job.layout),
        next_due=None if due is None else utc_text(due),
        watch=None if job.watch is None else _watch(job.watch, saved, state, found),
    )


def _watch(
    watch: Watch, saved: SavedJob, state: JobState, found: Sequence[SavedFinding]
) -> records.JobWatch:
    # One whose time has not come is not given: it is not to reach you yet.
    due = [(each.finding, each.due_at) for each in found if each.dropped_at is None]
    shown = [_found(one, at) for one, at in due if at is not None]
    until = None if saved.job.until is None else saved.job.until.words
    over = None if saved.standing is None else saved.standing.over
    asks = over is not None and over == until != saved.job.kept_on and state == "on"
    return records.JobWatch(
        kind="web" if watch.account is None else "email",
        found=tuple(shown[:MOST_FOUND]),
        over=over if asks else None,
    )


def _found(finding: Finding, due_at: str) -> records.WatchFinding:
    written = "outside" if finding.outside else "model"
    return records.WatchFinding(
        id=finding.id,
        headline=marked(finding.headline, written),
        words=marked(finding.words, written),
        needs_owner=bool(finding.user_must) or finding.question is not None,
        due_at=due_at,
    )


def layout_record(layout: JobLayout) -> records.JobLayout:
    """Give how a job's page is laid out as the link shows it."""
    return records.JobLayout(
        top=layout.top,
        left=layout.left,
        right=layout.right,
        off=layout.off,
        names=tuple(
            records.JobPartName(part=part, name=name) for part, name in layout.names
        ),
    )


def layout_of(record: records.JobLayout) -> JobLayout | str:
    """Give the layout that a record of the link asks for, or what is wrong with it."""
    fields: JsonObject = {
        "top": [*record.top],
        "left": [*record.left],
        "right": [*record.right],
        "off": [*record.off],
        "names": {each.part: each.name for each in record.names},
    }
    return layout_problem(fields) or layout_from_fields(fields)


def _words(text: str, job: ScheduledJob) -> records.MarkedText:
    # Words set down after their chat read outside text may hold that text.
    return marked(text, "outside" if job.outside else "you")


def _told(job: ScheduledJob) -> tuple[records.ToldLine, ...]:
    return tuple(
        records.ToldLine(
            text=_words(line.text, job), chat=line.chat, message=line.message
        )
        for line in job.told
    )


def _send(line: SendLine) -> records.JobSend:
    return records.JobSend(tool=line.tool, to=line.to, name=line.name, most=line.most)


def _start(start: Start) -> records.JobStart:
    match start:
        case AtTimes(times, days):
            return records.AtTimesStart(times=times, days=days)
        case Every(minutes):
            return records.EveryStart(minutes=minutes)
        case Once(at):
            return records.OnceStart(at=at)
        case OnEmail(account, senders):
            return records.EmailStart(account=account, senders=senders)


def _standing(standing: Standing) -> records.JobStanding:
    # A model wrote these words, after outside text or not.
    written = "outside" if standing.outside else "model"
    return records.JobStanding(
        headline=marked(standing.headline, written),
        line=marked(standing.line, written) if standing.line else None,
        next=tuple(
            records.JobNextStep(text=marked(step.text, written), date=step.date)
            for step in standing.next
        ),
        due_at=standing.due_at,
        session=standing.session_id,
        kept_here=standing.kept_here,
    )


def _first_look(job: ScheduledJob, script: str | None) -> records.FirstLook | None:
    if job.wake_on_change is not None:
        return records.FirstLook(addresses=job.wake_on_change)
    if job.wake_test is None:
        return None
    # A wake test whose file is gone still names the look the job takes;
    # its run is refused until the file is back.
    text = None if script is None else _script_text(script)
    return records.FirstLook(script=text, addresses=())


def _script_text(script: str) -> records.MarkedText:
    # A file's lines are marked as from outside, whoever wrote them. A
    # script written by hand has no size limit, and a text past the link's
    # limit is cut, so one long script cannot make the answer too long to
    # send. The whole file stays in the checks folder.
    return marked_up_to_limit(script, "outside", None)


def jobs_mark(
    jobs: Sequence[records.Job],
    drafts: Sequence[records.JobDraft],
    skips: Sequence[JobSkip],
) -> str:
    """Give the mark of the jobs: it moves whenever `job.list` would answer otherwise.

    It is worked out from the answer itself, so a change no saved
    row shows, such as an edit of a first look's script or a due time
    passing, moves it too. The due times you skipped are in it, which the
    page of each job shows.
    """
    shown = [
        [to_wire(job) for job in jobs],
        [to_wire(draft) for draft in drafts],
        [[skip.job_id, skip.due_at] for skip in skips],
    ]
    return hashlib.sha256(canonical_json(shown).encode("utf-8")).hexdigest()
