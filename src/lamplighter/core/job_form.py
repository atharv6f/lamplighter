"""A job from the form you fill in. Pure.

The form's fields are put over the job's own, and the reader that checks
every saved job checks the result, so a form is held to the same rules and
a problem is said in the same words. For a change, a field the form leaves
out keeps the job's value: whether it is paused or over, and whether its
chat read outside text, are never on the form.

A job has a check of its own only when the form asks for one. A check
judges whether a run did what the job's words ask. So a change that leaves
the words alone keeps the check, and a new time, limit or account waits for
no drafter, unless the form asks for a new check or for none.
"""

import re
from collections.abc import Set
from dataclasses import replace

from lamplighter.core.job_change import sends_that_stay
from lamplighter.core.job_told import with_brief
from lamplighter.ports import (
    JsonValue,
    OnEmail,
    ScheduledJob,
    Start,
    ToldLine,
    job_fields,
    job_from_fields,
    starts_asked,
    told_text,
)
from lamplighter.ports.owner_records import JobForm

MOST_ID_CHARS = 40
_NOT_IN_AN_ID = re.compile(r"[^a-z0-9]+")
NOT_SHOWN_START = (
    "This job starts in a way that this form can't show. Ask for the change in a chat."
)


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
    form: JobForm, job: tuple[str, ScheduledJob | None], zone: str
) -> ScheduledJob | str:
    """Give the job the form makes, or why it makes none.

    `job` is the new job's id with None, or the id of the job the form
    changes with that job. `zone` is a new job's; one that is changed keeps its
    own. It has the check of the job it changes when it keeps that one. A new
    check is left for the drafter, so any other job has the claims check here.
    """
    job_id, before = job
    fields: dict[str, JsonValue] = {"id": job_id, "zone": zone}
    if before is not None:
        fields = dict(job_fields(before))
    fields.pop("check", None)
    starts = _starts(form, before)
    if isinstance(starts, str):
        return starts
    fields.update(starts)
    fields.update(_words(form, before))
    fields.update(_the_rest(form))
    if before is not None:
        # The form adds no place to send to. It keeps those there were.
        tools = form.connector_tools
        fields["sends"] = sends_that_stay(
            before,
            "told" not in _words(form, before) and fields.get("skill") == before.skill,
            before.connector_tools if tools is None else tools,
        )
    made = job_from_fields({k: v for k, v in fields.items() if v is not None})
    if (
        isinstance(made, str)
        or before is None
        or not _keeps_its_check(form, before, made)
    ):
        return made
    return replace(made, check=before.check)


def _keeps_its_check(form: JobForm, before: ScheduledJob, after: ScheduledJob) -> bool:
    # A change keeps the job's check when it leaves the job's words as they are
    # and says nothing of a check: you ask for a new one, or for none, when it
    # judges the job wrong. A coding job's check is its repository's tests, so a
    # job that starts or stops coding keeps none.
    coding = before.code is not None or after.code is not None
    return not coding and form.draft_check is None and after.told == before.told


def _starts(form: JobForm, before: ScheduledJob | None) -> dict[str, JsonValue] | str:
    # The start the form sets, or nothing for a change that leaves it.
    given = _given(times=form.times, every_minutes=form.every_minutes, once=form.once)
    if before is not None and not given:
        return {}
    if before is not None and not _is_shown(before.starts):
        return NOT_SHOWN_START
    starts = starts_asked({**given, **_given(days=form.days)})
    return starts if isinstance(starts, str) else {"starts": starts}


def _is_shown(starts: tuple[Start, ...]) -> bool:
    # The form holds one start, and only by the clock. Saving it over any other
    # would take a start away that you never saw.
    return len(starts) == 1 and not isinstance(starts[0], OnEmail)


def _words(form: JobForm, before: ScheduledJob | None) -> dict[str, JsonValue]:
    found = _given(name=form.name)
    if before is None:
        return {**found, "told": [{"text": form.brief}]}
    # The same words back keep the lines they are, and where each came from.
    if form.brief.strip() != told_text(before):
        told = with_brief(before.told, ToldLine(form.brief))
        found["told"] = job_fields(replace(before, told=told))["told"]
    return found


def _the_rest(form: JobForm) -> dict[str, JsonValue]:
    # Each field the form sets, None for one it takes away.
    found: dict[str, JsonValue] = {
        "channel": "terminal" if form.reply_place == "mac" else "telegram",
        "permission_mode": form.mode,
    }
    found.update(
        _given(
            catch_up_hours=form.catch_up_hours,
            wait_hours=form.wait_hours,
            telling=form.telling,
            connector_tools=form.connector_tools,
            code=form.repo,
            base=form.base,
        )
    )
    if form.limits is not None:
        found["max_steps"] = form.limits.steps
        found["max_seconds"] = form.limits.seconds
        found["max_micro_dollars"] = form.limits.cost
    # An empty one takes the job's away.
    if form.skill is not None:
        found["skill"] = form.skill or None
    if form.model is not None:
        found["model"] = form.model or None
    if form.until is not None:
        found["until"] = _given(date=form.until.date, words=form.until.words) or None
    if form.first_look_addresses is not None:
        found["wake_test"] = None
        found["wake_on_change"] = list(form.first_look_addresses) or None
    return found


def _given(**values: JsonValue | tuple[str, ...]) -> dict[str, JsonValue]:
    # The fields the form fills in, each list as JSON has it.
    return {
        key: list(value) if isinstance(value, tuple) else value
        for key, value in values.items()
        if value is not None
    }
