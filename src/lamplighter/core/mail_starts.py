"""Which jobs new email starts, and up to where each one's mail was looked at. Pure.

Each job has a mark of its own in each account whose mail starts it. The mark
moves only in the write that also saves the run's row, so a kill at any point
makes no mail lost, and no mail start two runs of a job.
"""

from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass
from datetime import datetime, timedelta

from lamplighter.core.job_state import job_state
from lamplighter.core.look_result import OwedMail, with_owed
from lamplighter.core.occurrence_facts import facts_of
from lamplighter.ports import (
    ArrivedMail,
    MailMark,
    NewMail,
    OccurrenceRow,
    OnEmail,
    SavedMailMark,
    ScheduledJob,
    utc_text,
)

# A job's start in one account: the job's id, then the account's.
type MailPlace = tuple[str, str]


@dataclass(frozen=True, slots=True)
class MailLook:
    """What a look at an account found, from which mark and for which senders."""

    before: MailMark
    senders: tuple[str, ...]
    found: NewMail


@dataclass(frozen=True, slots=True)
class MailPlan:
    """What a tick writes for new email: the rows of runs to start, and the marks."""

    rows: tuple[OccurrenceRow, ...]
    marks: tuple[SavedMailMark, ...]


def starts_by_mail(job: ScheduledJob) -> bool:
    """Say whether new email starts the job, so it may run with no time of its own."""
    return any(isinstance(start, OnEmail) for start in job.starts)


def mail_starts(jobs: Sequence[ScheduledJob]) -> dict[MailPlace, OnEmail]:
    """Give each start by new email of the jobs, by its place."""
    return {
        (job.id, start.account): start
        for job in jobs
        for start in job.starts
        if isinstance(start, OnEmail)
    }


def mail_plan(
    jobs: Sequence[ScheduledJob],
    marks: Mapping[MailPlace, MailMark],
    looks: Mapping[MailPlace, MailLook],
    now: datetime,
    busy: Set[str],
    newest_due: Mapping[str, str],
    check_hashes: Mapping[str, str | None],
    owed: Mapping[str, OwedMail],
) -> MailPlan:
    """Give the runs that new email starts at `now`, and every mark that changes.

    `marks` are the saved ones, and `looks` what was found since. `busy` holds
    the ids of the jobs with a run that has not ended, or that starts now:
    their mail waits for it. So does a paused job's. A start seen for the first
    time gets its mark at `now`, so no mail from before it counts, and one that
    is gone, or whose job ended, loses its mark. All the new mail of one job
    starts one run. `owed` is the mail that a check's failed looks left, which goes
    with the new, or starts a run by itself.
    """
    alive = [job for job in jobs if job_state(job, now) != "ended"]
    starts = mail_starts(alive)
    new = MailMark(utc_text(now))
    changed: dict[MailPlace, MailMark | None] = {p: None for p in marks.keys() - starts}
    changed.update({place: new for place in starts.keys() - marks})
    rows: list[OccurrenceRow] = []
    for job in alive:
        if job_state(job, now) != "on" or job.id in busy:
            continue
        found = _found(job, starts, marks, looks)
        changed.update({(job.id, each): one.upto for each, one in found.items()})
        mail = tuple(
            ArrivedMail(account, one.ids, one.more)
            for account, one in found.items()
            if one.ids
        )
        left = owed.get(job.id)
        if mail or (left is not None and left.again):
            accounts = [each for id_, each in starts if id_ == job.id]
            mail = with_owed(mail, left, accounts)
        if mail:
            facts = facts_of(job, check_hashes, now)
            rows.append(facts.mailed(_free_second(job.id, now, newest_due), mail))
    return MailPlan(
        tuple(rows), tuple(SavedMailMark(*p, changed[p]) for p in sorted(changed))
    )


def _found(
    job: ScheduledJob,
    starts: Mapping[MailPlace, OnEmail],
    marks: Mapping[MailPlace, MailMark],
    looks: Mapping[MailPlace, MailLook],
) -> dict[str, NewMail]:
    # What was found in each of the job's accounts. A look from another mark
    # than the saved one was used already, and one for other senders is of a
    # start that you changed since.
    found: dict[str, NewMail] = {}
    for (job_id, account), start in starts.items():
        look = looks.get((job_id, account))
        if job_id != job.id or look is None:
            continue
        if (
            look.before == marks.get((job_id, account))
            and look.senders == start.senders
        ):
            found[account] = look.found
    return found


def _free_second(job_id: str, now: datetime, newest_due: Mapping[str, str]) -> datetime:
    # A job has one row for each due time, so a run by new email takes the
    # second after the job's newest one when that is not yet past.
    second = now.replace(microsecond=0)
    newest = newest_due.get(job_id)
    if newest is None:
        return second
    return max(second, datetime.fromisoformat(newest) + timedelta(seconds=1))
