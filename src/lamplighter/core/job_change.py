"""A job with some of its fields changed, as a chat asks for them. Pure.

Only what is given changes. The job is then read by the jobs file's own
reader, so a change is held to the rules a job written by hand is, and a
problem is said in the same words.
"""

import dataclasses
from collections.abc import Mapping, Sequence

from lamplighter.core.job_form import job_from_keys
from lamplighter.core.job_table import job_keys
from lamplighter.ports import JobLimits, JsonValue, ScheduledJob, toml_value

# The arguments that say when a job runs. Giving one of the first three
# replaces the whole schedule: a job has exactly one of them.
_FORMS = ("times", "every_minutes", "once")
SCHEDULE = (*_FORMS, "days")
DAYS_UNSAID = "This job has no days yet. Give days with times, all seven for every day."
NOT_WRITABLE = (
    "A job holds only text, numbers, true or false, and lists of text."
    " Give its fields as those."
)
NO_TIMES = "This job runs at no set time of day. Give times with days."


def changed_job(
    job: ScheduledJob,
    given: Mapping[str, JsonValue],
    connector_tools: Sequence[str] | None,
    reader: tuple[str, JobLimits],
    at: str,
) -> ScheduledJob | str:
    """Give the job with what is given changed, or why it can't be so.

    `given` may hold the schedule's keys, `brief`, `skill`, whose empty text
    takes the job's away, and `paused`, whose pause is written as made at
    `at`. `connector_tools` are all the tools of the accounts it may use from
    now on, or None to leave them as they are.
    `reader` is the zone and the limits the jobs file is read with.
    """
    zone, limits = reader
    if any(toml_value(value) is None for value in given.values()):
        return NOT_WRITABLE
    keys = _rescheduled(job, given, job_keys(job, limits))
    if isinstance(keys, str):
        return keys
    if "brief" in given:
        keys["brief"] = given["brief"]
    if "skill" in given:
        keys.pop("skill", None)
        if given["skill"]:
            keys["skill"] = given["skill"]
    if connector_tools is not None:
        keys["connector_tools"] = list(connector_tools)
    changed = job_from_keys(keys, zone, limits)
    paused = given.get("paused")
    if isinstance(changed, str) or paused is None or job.enabled is not paused:
        return changed
    return dataclasses.replace(
        changed, enabled=not paused, paused_at=at if paused else None
    )


def only_pauses(before: ScheduledJob, after: ScheduledJob) -> bool:
    """Say whether all a change does is to pause a job that was on."""
    paused = dataclasses.replace(before, enabled=False, paused_at=after.paused_at)
    return before.enabled and after == paused


def _rescheduled(
    job: ScheduledJob, given: Mapping[str, JsonValue], keys: dict[str, JsonValue]
) -> dict[str, JsonValue] | str:
    # The keys with the schedule asked for, or why it can't be read as one.
    # Times given alone keep the job's days, as "make it 8 instead" means.
    asked = {key: given[key] for key in SCHEDULE if key in given}
    if not asked:
        return keys
    if not any(key in asked for key in _FORMS):
        if job.times is None:
            return NO_TIMES
        return {**keys, **asked}
    if "times" in asked and "days" not in asked:
        if job.times is None:
            # The file reads times with no days as every day, which nobody
            # said here.
            return DAYS_UNSAID
        asked["days"] = list(job.days or ())
    kept = {key: value for key, value in keys.items() if key not in SCHEDULE}
    return {**kept, **asked}
