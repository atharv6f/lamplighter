"""A job with some of its fields changed, as a chat asks for them. Pure.

Only what is given changes. The reader that checks every saved job checks
the result, so a problem is said in the same words.
"""

import dataclasses
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import cast

from lamplighter.core.job_layout import moves_asked, rearranged
from lamplighter.core.job_state import ends_at, job_state
from lamplighter.core.job_told import with_brief, with_line, without_line
from lamplighter.core.mail_starts import starts_by_mail
from lamplighter.core.schedule import next_after
from lamplighter.ports import (
    CLOCK_FIELDS,
    AtTimes,
    JsonValue,
    OnEmail,
    ScheduledJob,
    Start,
    ToldLine,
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

    `given` may hold the start's fields, `name`, `skill`, `model` and `page`, whose
    empty text takes the job's away, `paused`, and `brief`, which comes in place of all
    the job was told. `no_longer` takes one line away of what it was told since its
    brief, and `from_now_on` adds one. A `from_chat` and `message` beside them say
    which message they came from. `page_parts` moves the parts of its page.
    `connector_tools` are all the tools of the accounts it may use from now on, or
    None to leave them as they are. `sends`, when given, are all the places it may
    send to by itself, as they are saved.
    """
    made = _told_and_laid_out(job, given)
    if isinstance(made, str):
        return made
    starts = _starts(job, given)
    if isinstance(starts, str):
        return starts
    fields: dict[str, JsonValue] = {**job_fields(made), **starts}
    if "name" in given:
        fields["name"] = given["name"]
    for name, field in (("skill", "skill"), ("model", "model"), ("page", "keeps")):
        if name in given:
            fields[field] = given[name] or None
    if connector_tools is not None:
        fields["connector_tools"] = list(connector_tools)
    tools = job.connector_tools if connector_tools is None else connector_tools
    fields["sends"] = given.get("sends") or None
    if "sends" not in given:
        same = "brief" not in given and fields.get("skill") == job.skill
        fields["sends"] = sends_that_stay(job, same, tools)
    fields = {key: value for key, value in fields.items() if value is not None}
    changed = job_from_fields(fields)
    paused = given.get("paused")
    if isinstance(changed, str) or paused is None:
        return changed
    return paused_from(changed, now) if paused else turned_on(changed, now)


def _told_and_laid_out(
    job: ScheduledJob, given: Mapping[str, JsonValue]
) -> ScheduledJob | str:
    # A line goes before one is added, so "not that any more, but this" finds the
    # line it means.
    told: tuple[ToldLine, ...] | str = job.told
    if "brief" in given:
        told = with_brief(told, _line_of(given, "brief"))
    if "no_longer" in given:
        told = without_line(told, str(given["no_longer"]))
    if isinstance(told, str):
        return told
    if "from_now_on" in given:
        told = with_line(told, _line_of(given, "from_now_on"))
    moves = moves_asked(given.get("page_parts"))
    layout = rearranged(job.layout, moves) if moves else job.layout
    if isinstance(layout, str):
        return layout
    return dataclasses.replace(job, told=told, layout=layout)


def _line_of(given: Mapping[str, JsonValue], name: str) -> ToldLine:
    # The line with the message it came from, when the call names one.
    text = str(given[name])
    if "message" not in given:
        return ToldLine(text)
    return ToldLine(text, str(given["from_chat"]), cast(int, given["message"]))


def sends_that_stay(
    job: ScheduledJob, same_work: bool, connector_tools: Sequence[str]
) -> list[JsonValue] | None:
    """Give the job's places to send to that a change leaves, None for none.

    You agreed to them for the brief and the skill the job has, so another of either
    takes them away. So does taking away the account that it sends with. A thing you
    tell it beside its brief leaves them.
    """
    lines = job_fields(job).get("sends")
    if not same_work or not isinstance(lines, list):
        return None
    kept: list[JsonValue] = [
        line
        for line in lines
        if isinstance(line, dict) and line.get("tool") in connector_tools
    ]
    return kept or None


def only_sends_less(before: ScheduledJob, after: ScheduledJob) -> bool:
    """Say whether all a change does is to take away places the job may send to."""
    fewer = set(after.sends) < set(before.sends)
    return fewer and after == dataclasses.replace(before, sends=after.sends)


def only_another_model(before: ScheduledJob, after: ScheduledJob) -> bool:
    """Say whether all a change does is to give the job another model.

    One that sends out what was kept on this Mac changes more than that.
    """
    return after == dataclasses.replace(before, model=after.model)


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


def only_time_or_words(
    before: ScheduledJob, after: ScheduledJob, now: datetime
) -> bool:
    """Say whether a change gives a job new words, times or page, or a pause, only.

    It may then use, send to and be started by just what it could before. One that is
    paused or over stays so.
    """
    same = dataclasses.replace(
        before,
        name=after.name,
        told=after.told,
        layout=after.layout,
        starts=after.starts,
        # What goes with new words: their marks, and a check that fits them.
        kept_here=after.kept_here,
        outside=after.outside,
        check=after.check,
    )
    by_mail = [
        [start for start in job.starts if isinstance(start, OnEmail)]
        for job in (before, after)
    ]
    if by_mail[0] != by_mail[1]:
        return False
    return after == same or after == paused_from(same, now)


def never_runs(job: ScheduledJob, now: datetime) -> bool:
    """Say whether no time of the job is to come, and no new email starts it.

    One that is paused or over is looked at as if it were on: its new times are
    for when it is.
    """
    return not starts_by_mail(job) and next_after(turned_on(job, now), now) is None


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
