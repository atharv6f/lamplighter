"""A job as the keys of its table in the jobs file, each default left out. Pure.

A key the file would fill in by itself is not written, so a job set up
from the app reads as one you wrote by hand, and its budgets follow the
run settings unless it has its own.
"""

import math
from collections.abc import Mapping

from lamplighter.ports import (
    CLAIMS,
    DEFAULT_WAIT_HOURS,
    WEEKDAYS,
    JobLimits,
    JsonValue,
    ScheduledJob,
    toml_value,
)

# What the jobs file fills in for a late start that is not written.
_CATCH_UP_HOURS = 12


def job_keys(job: ScheduledJob, limits: JobLimits) -> dict[str, JsonValue]:
    """Give the keys of the job's table, in the file's order, each default left out.

    Read back with `limits`, the table gives `job` again. The budgets are
    bounded by `[code]`'s limits for a coding job, as the file reads them.
    """
    bound = _bound_of(job, limits)
    keys: dict[str, JsonValue] = {"id": job.id}
    keys.update(_schedule_keys(job))
    keys["brief"] = job.brief
    if job.channel != "telegram":
        keys["channel"] = "mac"
    keys.update(_flag("private", job.private, False))
    keys.update(_flag("outside", job.outside, False))
    keys.update(_flag("catch_up_hours", job.catch_up_hours, _CATCH_UP_HOURS))
    keys.update(_flag("wait_hours", job.wait_hours, DEFAULT_WAIT_HOURS))
    keys.update(_flag("max_steps", job.max_steps, bound.max_steps))
    keys.update(_flag("max_seconds", job.max_seconds, bound.max_seconds))
    if job.max_micro_dollars != bound.max_micro_dollars:
        keys["max_dollars"] = dollars_of(job.max_micro_dollars)
    keys.update(_flag("enabled", job.enabled, True))
    keys.update(_flag("paused_at", job.paused_at, None))
    keys.update(_flag("check", job.check, CLAIMS))
    keys.update(_flag("wake_test", job.wake_test, None))
    if job.wake_on_change is not None:
        keys["wake_on_change"] = list(job.wake_on_change)
    if job.connector_tools:
        keys["connector_tools"] = list(job.connector_tools)
    keys.update(_flag("code", job.code, None))
    keys.update(_flag("base", job.base, None))
    keys.update(_flag("permission_mode", job.permission_mode, "auto"))
    keys.update(_flag("telling", job.telling, "always"))
    keys.update(_flag("skill", job.skill, None))
    keys.update(_flag("from_chat", job.from_chat, None))
    return keys


def table_text(keys: Mapping[str, JsonValue]) -> str:
    """Give the job's table as TOML lines, its header first and a line end last."""
    lines = ["[[jobs]]"]
    for key, value in keys.items():
        written = toml_value(value)
        if written is None:
            # Only `job_keys` gives these keys, and it gives none of another kind.
            raise ValueError(f"{key} holds a value no job holds")
        lines.append(f"{key} = {written}")
    return "\n".join(lines) + "\n"


def changed_keys(
    before: Mapping[str, JsonValue], after: Mapping[str, JsonValue]
) -> dict[str, str | None]:
    """Give each key to set, as TOML writes its value, and each to take away, as None.

    A key with the same value in both is left out, so its line in the file,
    and any comment beside it, stays as you wrote it.
    """
    changed: dict[str, str | None] = {
        key: toml_value(value)
        for key, value in after.items()
        if before.get(key) != value
    }
    changed.update({key: None for key in before if key not in after})
    return changed


def dollars_of(micro_dollars: int) -> float:
    """Give the smallest number of dollars the file reads as exactly these millionths.

    The file floors dollars times a million, and a float such as 0.333333
    times a million is 333332.99999999994, which would floor one short.
    """
    dollars = micro_dollars / 1_000_000
    while math.floor(dollars * 1_000_000) < micro_dollars:
        dollars = math.nextafter(dollars, math.inf)
    return dollars


def _schedule_keys(job: ScheduledJob) -> dict[str, JsonValue]:
    if job.times is not None:
        keys: dict[str, JsonValue] = {"times": list(job.times)}
        if job.days is not None and job.days != WEEKDAYS:
            keys["days"] = list(job.days)
        return keys
    if job.every_minutes is not None:
        return {"every_minutes": job.every_minutes}
    # A job has exactly one of the three forms.
    return {"once": job.once}


def _flag(key: str, value: JsonValue, default: JsonValue) -> dict[str, JsonValue]:
    return {} if value == default else {key: value}


def _bound_of(job: ScheduledJob, limits: JobLimits) -> JobLimits:
    # A coding job's budgets are read against `[code]`'s limits.
    coding = limits.coding
    if job.code is None or coding is None:
        return limits
    return JobLimits(coding.max_steps, coding.max_seconds, coding.max_micro_dollars)
