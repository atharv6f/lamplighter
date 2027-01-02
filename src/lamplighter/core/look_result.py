"""What the service keeps of a look: what it found, that it failed, and what it owes.

A look that failed read none of its email, or not all of it. So the next one is
given that email too, and a check that fails twice in a row says so in its chat. Pure.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from lamplighter.core.job_runs import job_of
from lamplighter.core.look_ending import LookFinding, acted_by, look_said
from lamplighter.core.taint import holds_outside_text
from lamplighter.ports import (
    NOTHING_NEW,
    RUN_STARTED,
    SIGN_IN_NEEDED,
    ArrivedMail,
    Event,
    Finding,
    FindingQuestion,
    OccurrenceRow,
    OccurrenceState,
    ScheduledJob,
)
from lamplighter.ports.mailbox import MOST_NEW_MAIL

# The reason of a job you paused, ended or removed while it waited to start.
CALLED_OFF = "called_off"
# After how many failed looks in a row the check says that it can't look.
TOLD_AFTER = 2
# How long a check of email waits before it looks again by itself, after its first
# failed look, its second and each later one. What stopped it, such as a model that is
# starting, has often passed in minutes, and what hasn't must not cost a run an hour.
LOOK_AGAIN_AFTER = (timedelta(minutes=5), timedelta(hours=1), timedelta(hours=6))
_FAILED: tuple[OccurrenceState, ...] = (
    "failed",
    "refused",
    "delivery_failed",
    "expired",
)
# These are no trouble of the check's. A sign-in has its own line under Needs you.
_NO_TROUBLE = (CALLED_OFF, SIGN_IN_NEEDED)


@dataclass(frozen=True, slots=True)
class OwedMail:
    """The email of a check's looks that failed since its last good one.

    `again` says that the check looks at it now, without waiting for new email.
    """

    mail: tuple[ArrivedMail, ...]
    again: bool


def findings_of(row: OccurrenceRow, events: Sequence[Event]) -> list[Finding]:
    """Give what the look of `row` found, as it is kept until you are told."""
    said = look_said(events)
    if said is None:
        return []
    job = job_of(row)
    outside = any(map(holds_outside_text, events))
    kept_here = any(
        event.type == RUN_STARTED and event.payload.get("kept_here") is True
        for event in events
    )
    return [
        replace(
            _finding(row, job, f"{row.key}#{n}", found, events[-1].at),
            outside=outside,
            kept_here=kept_here,
        )
        for n, found in enumerate(said.findings, start=1)
    ]


def trouble_of(row: OccurrenceRow, looks_at: str, at: str) -> Finding:
    """Give what the check says after its second failed look in a row, that of `row`."""
    return Finding(
        id=f"{row.key}#trouble",
        job_id=row.job_id,
        session_id=row.session_id or "",
        headline="I couldn't look, twice in a row",
        words=(
            f"I couldn't read {looks_at}. I go on trying, and I look at what came in"
            " the meantime as soon as I can."
        ),
        found_at=at,
        kind="trouble",
        kept_here=job_of(row).kept_here,
    )


def failed_in_a_row(rows: Sequence[OccurrenceRow]) -> int:
    """Count the check's failed looks since its last good one. `rows` are newest first.

    What was no trouble of the check's isn't counted.
    """
    return sum(
        (row.reason or "").partition(":")[0] not in _NO_TROUBLE
        for row in _since_a_good_look(rows)
    )


def owed_mail(rows: Sequence[OccurrenceRow], now: datetime) -> OwedMail | None:
    """Give the email a check still has to look at, or None for none.

    `rows` are the check's, newest first. A look that took over the email of the one
    before it holds that too, so the newest that failed holds all of it.
    """
    failed = _since_a_good_look(rows)
    if not failed or not failed[0].mail:
        return None
    wait = LOOK_AGAIN_AFTER[min(len(failed), len(LOOK_AGAIN_AFTER)) - 1]
    ended = datetime.fromisoformat(failed[0].ended_at or failed[0].claimed_at)
    return OwedMail(failed[0].mail, again=now - ended >= wait)


def with_owed(
    mail: Sequence[ArrivedMail], owed: OwedMail | None, accounts: Sequence[str]
) -> tuple[ArrivedMail, ...]:
    """Give new email with what is owed before it, for the accounts still looked at.

    More than one run may be given is only counted, the oldest first, as for new email.
    """
    if owed is None:
        return tuple(mail)
    new = {each.account: each for each in mail}
    old = {each.account: each for each in owed.mail if each.account in accounts}
    return tuple(
        _joined(old.get(account), new.get(account))
        for account in accounts
        if account in old or account in new
    )


def _joined(old: ArrivedMail | None, new: ArrivedMail | None) -> ArrivedMail:
    if old is None or new is None:
        found = old or new
        assert found is not None
        return found
    ids = tuple(dict.fromkeys((*old.ids, *new.ids)))
    left_out = max(0, len(ids) - MOST_NEW_MAIL)
    return ArrivedMail(new.account, ids[left_out:], old.more + new.more + left_out)


def _since_a_good_look(rows: Sequence[OccurrenceRow]) -> list[OccurrenceRow]:
    failed: list[OccurrenceRow] = []
    for row in rows:
        if row.state == "ok" or (row.state, row.reason) == ("skipped", NOTHING_NEW):
            break
        # A time that was skipped, or a look still going on, says nothing yet.
        if row.state in _FAILED:
            failed.append(row)
    return failed


def _finding(
    row: OccurrenceRow, job: ScheduledJob, name: str, found: LookFinding, at: str
) -> Finding:
    topics = () if job.watch is None else job.watch.tells
    asked = found.question
    return Finding(
        id=name,
        job_id=row.job_id,
        session_id=row.session_id or "",
        headline=found.headline,
        words=found.words,
        found_at=at,
        topic=topics[found.topic - 1].about if topics else None,
        user_must=found.user_must,
        otherwise=found.otherwise,
        by=None if found.by is None else acted_by(found.by, ZoneInfo(job.zone)),
        question=None if asked is None else FindingQuestion(asked.text, asked.answers),
    )
