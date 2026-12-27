"""A job, its schedule and how its runs went, in the words a model reads. Pure.

The run ledger keeps how a time of a job went as a state and a code, such
as `failed` and `failed:no_model`. A model told only the code guessed at
what it meant, so each is said here in words.
"""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import cast
from zoneinfo import ZoneInfo

from lamplighter.core.job_ending import JobEndingKind
from lamplighter.core.job_state import job_state
from lamplighter.core.run_end_words import why_it_ended
from lamplighter.core.run_view import RunReason
from lamplighter.ports import (
    WEEKDAYS,
    AtTimes,
    Every,
    OccurrenceRow,
    Once,
    OnEmail,
    ScheduledJob,
    Start,
    awaited_account,
    name_of_account,
)

_REFUSED = {
    "check_missing": "its check is not in the checks folder",
    "skill_missing": "the skill it works by is not in use",
    "repo_missing": "the repository it codes in is not in the settings",
    "model_missing": "the model it runs on is not one it can use now",
    "no_config": "no version of the settings is in use",
    "local_model_down": "the model on this Mac was not running",
    "connector_missing": "an account it uses is not connected",
    "connector_held_back": "an account it uses has a change the person must review",
    "sign_in_needed": "an account it uses needs the person to sign in again",
    "called_off": "the person paused, ended or removed the job while it waited",
    "daily_cap": "the day's cap on use was reached",
    "workspace": "its copy of the repository could not be made",
}
_SKIPPED = {
    "nothing_new": "its first look found nothing new",
    "collapsed": "a later time came before the Mac was back",
    "overlap": "the run before it had not ended",
    "too_late": "the Mac was asleep or off for too long",
    "you": "the person asked to skip it",
}
_CHECK = "check:"


def schedule_words(job: ScheduledJob, connected: Mapping[str, Sequence[str]]) -> str:
    """Give when a job runs, each of its starts in turn.

    One reads `at 09:00 on mon, fri`, `every 30 minutes`, `once, at ...` or
    `when new email from anyone comes into gmail`.
    Every day is said as such, since a model took a job with no days
    named for one it had to ask about. `connected` holds the tools of each
    account connected now, by the name a chat calls it by.
    """
    return ", and ".join(_start_words(start, connected) for start in job.starts)


def off_words(job: ScheduledJob, now: datetime) -> str | None:
    """Give why a job doesn't run at `now`, paused or ended, or None when it is on."""
    match job_state(job, now):
        case "on":
            return None
        case "paused":
            till = job.paused_until or "it is turned back on"
            return f"PAUSED: it doesn't run until {till}."
        case "ended":
            return "ENDED: it doesn't run any more, unless it is turned back on."


def _start_words(start: Start, connected: Mapping[str, Sequence[str]]) -> str:
    match start:
        case AtTimes(times, days):
            on = "every day" if days == WEEKDAYS else f"on {', '.join(days)}"
            return f"at {', '.join(times)} {on}"
        case Every(minutes):
            return f"every {minutes} minutes"
        case Once(at):
            return f"once, at {at}"
        case OnEmail(account, senders):
            whose = ", ".join(senders) or "anyone"
            into = name_of_account(account, connected)
            return f"when new email from {whose} comes into {into}"


def time_words(at: str, zone: ZoneInfo) -> str:
    """Give a saved time in the zone of its job, with its day: `Fri 2026-11-27 09:00`.

    A model that was given only the date took a Thursday for a Friday.
    """
    return f"{datetime.fromisoformat(at).astimezone(zone):%a %Y-%m-%d %H:%M}"


def outcome_words(row: OccurrenceRow, said: JobEndingKind | None) -> str:
    """Give how one time of a job went, with why when it did not go well.

    `said` is how the run itself said the job went, or None when it never did.
    A run that ends with a whole reply is "ok" to the ledger, also when the
    reply is that the job could not be done.
    """
    reason = row.reason or ""
    match row.state:
        case "running":
            return "running now"
        case "waiting":
            if awaited_account(row) is not None:
                return "waiting for the person to sign in again to an account it uses"
            return "waiting for the person's answer to its question"
        case "ok":
            return _said_words(said)
        case "failed":
            return f"failed, because {_failed(reason)}"
        case "delivery_failed":
            return f"{_said_words(said)}, but its reply could not be delivered"
        case "refused":
            return f"not run, because {_REFUSED.get(reason, 'it could not start')}"
        case "skipped":
            return f"skipped, because {_SKIPPED.get(reason, 'it could not start')}"
        case "expired":
            return "ended with a question nobody answered in time"


def _said_words(said: JobEndingKind | None) -> str:
    match said:
        case "could_not_finish":
            return "ended, saying that it could not finish"
        case "nothing_new":
            return "done, with nothing new to report"
        case "done" | None:
            return "done"


def accounts_words(
    job: ScheduledJob, connected: Mapping[str, Sequence[str]]
) -> str | None:
    """Give the names of the accounts a job uses, or None when it uses none.

    The job holds the names of tools, and `connected` the tools of each
    account connected now. A job that names a tool of no such account says
    so: its next run is refused until that account is back.
    """
    named = [
        name
        for name, tools in sorted(connected.items())
        if any(tool in tools for tool in job.connector_tools)
    ]
    known = {tool for tools in connected.values() for tool in tools}
    if any(tool not in known for tool in job.connector_tools):
        named.append("one that is not connected now")
    return ", ".join(named) or None


def _failed(reason: str) -> str:
    # A failed row keeps its run's reason and its detail, or the check that
    # failed it.
    if reason.startswith(_CHECK):
        return "its check said the result was not right"
    ended, _, detail = reason.partition(":")
    if ended not in ("limit", "cancelled", "failed"):
        return "it did not end well"
    return why_it_ended(cast(RunReason, ended), detail)
