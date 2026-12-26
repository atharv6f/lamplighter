"""A job from the form you fill in, read as the jobs file would read it. Pure.

The form's fields become the keys of the job's table, and the table is
read by the jobs file's own reader, so a form is held to exactly the
rules a job you write by hand is, and a problem is said in the same
words. For a change, a field the form leaves out keeps the job's value:
whether it is on, when it was paused, and whether its chat read outside
text are never on the form.

A job has a check of its own only when the form asks for one. A check
judges whether a run did what the job's words ask. So a change that leaves
the words alone keeps the check, and a new time, limit or account waits for
no drafter, unless the form asks for a new check or for none.
"""

import dataclasses
import re
from collections.abc import Mapping, Set

from lamplighter.core.job_table import dollars_of, job_keys, table_text
from lamplighter.ports import (
    CodeRepos,
    Failure,
    JsonValue,
    ScheduledJob,
    read_jobs_file,
    toml_string,
)
from lamplighter.ports.owner_records import JobForm

MOST_ID_CHARS = 40
_NOT_IN_AN_ID = re.compile(r"[^a-z0-9]+")
_SCHEDULE = ("times", "days", "every_minutes", "once")
_FIRST_LOOK = ("wake_test", "wake_on_change")


def new_job_id(name: str, taken: Set[str]) -> str | None:
    """Give an id from the name that no job had, or None if it has no letter or digit.

    The name is lowered and each run of other characters becomes one `-`.
    An id must start with a letter, so one that would not is given `job-`
    first. A taken id gets `-2`, `-3` and so on, cut to fit.
    """
    words = _NOT_IN_AN_ID.sub("-", name.lower()).strip("-")
    if not words:
        return None
    base = words if words[0].isalpha() else f"job-{words}"
    found = base[:MOST_ID_CHARS].rstrip("-")
    count = 1
    while found in taken:
        count += 1
        suffix = f"-{count}"
        found = base[: MOST_ID_CHARS - len(suffix)].rstrip("-") + suffix
    return found


def form_job(
    form: JobForm,
    job: tuple[str, ScheduledJob | None],
    zone: str,
    repos: CodeRepos,
) -> ScheduledJob | str:
    """Give the job the form makes, or the jobs file's words for why it is not one.

    `job` is the new job's id with None, or the id of the job in force the
    form changes with that job. It has the check of the job it changes when
    it keeps that one. A new check is left for the drafter, so any other job
    reads with the claims check here.
    """
    job_id, before = job
    keys: dict[str, JsonValue] = {"id": job_id} if before is None else job_keys(before)
    keys.pop("check", None)
    keys.update(_form_keys(form))
    made = job_from_keys(_without_none(keys), zone, repos)
    if (
        isinstance(made, str)
        or before is None
        or not _keeps_its_check(form, before, made)
    ):
        return made
    return dataclasses.replace(made, check=before.check)


def job_from_keys(
    keys: Mapping[str, JsonValue], zone: str, repos: CodeRepos
) -> ScheduledJob | str:
    """Give the job a table of these keys reads as, or why it reads as none."""
    text = f"v = 1\nzone = {toml_string(zone)}\n{table_text(keys)}"
    read = read_jobs_file(text.encode("utf-8"), repos)
    if isinstance(read, Failure):
        return read.message
    return read.jobs[0]


def _keeps_its_check(form: JobForm, before: ScheduledJob, after: ScheduledJob) -> bool:
    # A change keeps the job's check when it leaves the job's words as they are
    # and says nothing of a check: you ask for a new one, or for none, when it
    # judges the job wrong. A coding job's check is its repository's tests, so a
    # job that starts or stops coding keeps none.
    coding = before.code is not None or after.code is not None
    return not coding and form.draft_check is None and after.brief == before.brief


def _form_keys(form: JobForm) -> dict[str, JsonValue]:
    # Each key the form sets, None for a key it takes away.
    found: dict[str, JsonValue] = {"brief": form.brief}
    if (form.times, form.every_minutes, form.once) != (None, None, None):
        found.update(dict.fromkeys(_SCHEDULE))
        found.update(_given(times=form.times, days=form.days))
        found.update(_given(every_minutes=form.every_minutes, once=form.once))
    found["channel"] = "mac" if form.reply_place == "mac" else None
    found["private"] = True if form.private else None
    found.update(_given(catch_up_hours=form.catch_up_hours, wait_hours=form.wait_hours))
    if form.limits is not None:
        found["max_steps"] = form.limits.steps
        found["max_seconds"] = form.limits.seconds
        cost = form.limits.cost
        found["max_dollars"] = None if cost is None else dollars_of(cost)
    found["permission_mode"] = None if form.mode == "auto" else form.mode
    if form.telling is not None:
        found["telling"] = None if form.telling == "always" else form.telling
    if form.skill is not None:
        found["skill"] = form.skill or None
    if form.connector_tools is not None:
        found["connector_tools"] = list(form.connector_tools) or None
    found.update(_given(code=form.repo, base=form.base))
    if form.first_look_addresses is not None:
        found.update(dict.fromkeys(_FIRST_LOOK))
        found["wake_on_change"] = list(form.first_look_addresses) or None
    return found


def _given(**values: JsonValue | tuple[str, ...]) -> dict[str, JsonValue]:
    # The fields the form fills in, each list as the file writes it.
    return {
        key: list(value) if isinstance(value, tuple) else value
        for key, value in values.items()
        if value is not None
    }


def _without_none(keys: dict[str, JsonValue]) -> dict[str, JsonValue]:
    return {key: value for key, value in keys.items() if value is not None}
