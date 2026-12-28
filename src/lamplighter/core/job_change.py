"""A job with some of its fields changed, as a chat asks for them. Pure.

Only what is given changes. The reader that checks every saved job checks
the result, so a problem is said in the same words.
"""

import dataclasses
from collections.abc import Mapping, Sequence
from datetime import datetime

from lamplighter.core.job_state import ends_at, job_state
from lamplighter.ports import (
    CLOCK_FIELDS,
    AtTimes,
    JsonValue,
    OnEmail,
    ScheduledJob,
    Start,
    job_fields,
    job_from_fields,
    start_fields,
    starts_asked,
    utc_text,
)

# Giving one of these replaces every start by the clock that the job has.
_FORMS = ("times", "every_minutes", "once")
DAYS_UNSAID = "This job has no days yet. Give days with times, all seven for every day."
SEVERAL_TIMES = (
    "This job starts at several times. Give all of them: times with days, and the"
    " others as more_times."
)
NO_TIMES = "This job runs at no set time of day. Give times with days."


def changed_job(
    job: ScheduledJob,
    given: Mapping[str, JsonValue],
    connector_tools: Sequence[str] | None,
    now: datetime,
) -> ScheduledJob | str:
    """Give the job with what is given changed, or why it can't be so.

    `given` may hold the start's fields, `name`, `skill` and
    `page`, whose empty text takes the job's away, `paused`, and `brief`, which
    comes in place of all the job was told. A `from_chat` and `message` beside it
    say which message the brief came from. `connector_tools` are all the tools of
    the accounts it may use from now on, or None to leave them as they are.
    """
    fields = dict(job_fields(job))
    starts = _starts(job, given)
    if isinstance(starts, str):
        return starts
    fields.update(starts)
    if "name" in given:
        fields["name"] = given["name"]
    if "brief" in given:
        fields["told"] = [told_from(given)]
    if "skill" in given:
        fields.pop("skill", None)
        if given["skill"]:
            fields["skill"] = given["skill"]
    if "page" in given:
        fields.pop("keeps", None)
        if given["page"]:
            fields["keeps"] = given["page"]
    if connector_tools is not None:
        fields["connector_tools"] = list(connector_tools)
    changed = job_from_fields(fields)
    paused = given.get("paused")
    if isinstance(changed, str) or paused is None:
        return changed
    return paused_from(changed, now) if paused else turned_on(changed, now)


def told_from(given: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
    """Give the line of a brief, with the message it came from when one is named."""
    line = {"text": given["brief"]}
    if "message" not in given:
        return line
    return {**line, "chat": given["from_chat"], "message": given["message"]}


def paused_from(
    job: ScheduledJob, now: datetime, until: str | None = None
) -> ScheduledJob:
    """Give the job paused at `now`, up to the start of the day `until` if given.

    One that is paused already, or has ended, is left as it is.
    """
    if job_state(job, now) != "on":
        return job
    return dataclasses.replace(job, paused_at=utc_text(now), paused_until=until)


def ended(job: ScheduledJob, now: datetime) -> ScheduledJob:
    """Give the job ended at `now`. One that has ended is left as it is."""
    if job_state(job, now) == "ended":
        return job
    return dataclasses.replace(
        job, ended_at=utc_text(now), paused_at=None, paused_until=None
    )


def turned_on(job: ScheduledJob, now: datetime) -> ScheduledJob:
    """Give the job neither paused nor ended. One that is on is left as it is.

    A last day that has passed goes, and the words beside it stay.
    """
    if job_state(job, now) == "on":
        return job
    until, ends = job.until, ends_at(job)
    if until is not None and ends is not None and ends <= now:
        until = dataclasses.replace(until, date=None) if until.words else None
    return dataclasses.replace(
        job, paused_at=None, paused_until=None, ended_at=None, until=until
    )


def only_pauses(before: ScheduledJob, after: ScheduledJob, now: datetime) -> bool:
    """Say whether all a change does is to pause a job that was on at `now`."""
    return job_state(before, now) == "on" and after == paused_from(
        before, now, after.paused_until
    )


def _starts(
    job: ScheduledJob, given: Mapping[str, JsonValue]
) -> dict[str, JsonValue] | str:
    # The starts it has after the change, or why they can't be. Starts by the
    # clock and starts by new email are changed apart: what is said of one kind
    # leaves the other as it is.
    clock = {key: given[key] for key in CLOCK_FIELDS if key in given}
    if not clock and "on_email" not in given:
        return {}
    by_clock = tuple(each for each in job.starts if not isinstance(each, OnEmail))
    by_email = tuple(each for each in job.starts if isinstance(each, OnEmail))
    found = _by_clock(by_clock, clock) if clock else _saved(by_clock)
    if isinstance(found, str):
        return found
    if "on_email" not in given:
        return {"starts": [*found, *_saved(by_email)]}
    # An empty list takes every start by new email away.
    asked = {"on_email": given["on_email"]}
    mail = starts_asked(asked) if given["on_email"] != [] else []
    return mail if isinstance(mail, str) else {"starts": [*found, *mail]}


def _saved(starts: Sequence[Start]) -> list[JsonValue]:
    return [start_fields(each) for each in starts]


def _by_clock(
    starts: tuple[Start, ...], given: Mapping[str, JsonValue]
) -> list[JsonValue] | str:
    # The starts by the clock that are asked for. Times given alone keep the
    # job's days, and days alone its times, as "make it 8 instead" means, for a
    # job that has one start at times of the day. So do more times given alone,
    # as "also on Friday evening" means.
    asked = dict(given)
    if asked == {"times": []}:
        # The job is to start by new email only.
        return []
    only = starts[0] if len(starts) == 1 else None
    if not any(key in asked for key in _FORMS):
        if not isinstance(only, AtTimes):
            return SEVERAL_TIMES if len(starts) > 1 else NO_TIMES
        asked["times"] = list(only.times)
    if "times" in asked and "days" not in asked:
        if not isinstance(only, AtTimes):
            # Times with no days are every day, which nobody said here.
            return DAYS_UNSAID
        asked["days"] = list(only.days)
    return starts_asked(asked)
