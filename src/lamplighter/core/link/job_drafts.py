"""A job's draft as the owner link gives it: what it changes, what a save says. Pure.

A draft is compared with the job in force it changes as the link shows
both, field by field, so the differences use the contract's own names,
and the level row of `job.save` classes each one.
"""

from collections.abc import Sequence

from lamplighter.core.link.confirm_level import Difference, level_of
from lamplighter.core.link.levels_job_edit import JOB_EDIT_LEVELS
from lamplighter.core.link.marked_text import marked
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_wire import to_wire

# A job's fields that say nothing it does: which it is, where it was set up
# and when it is due.
_NOT_COMPARED = frozenset({"id", "job_hash", "from_chat", "next_due"})
_LABELS = {
    "times": "Its times",
    "days": "Its days",
    "every_minutes": "Every so many minutes",
    "once": "Once, at",
    "zone": "The zone of its times",
    "reply_place": "Where its result goes",
    "private": "Private",
    "read_outside": "Starts as having read outside text",
    "catch_up_hours": "Hours an occurrence may still run late",
    "wait_hours": "Hours a run waits on a question",
    "enabled": "On",
    "check": "Its check",
    "first_look": "Its first look",
    "connector_tools": "Connector tools it may use",
    "repo": "The repository it works on",
    "base": "The branch it starts from",
    "mode": "Its permission mode",
    "telling": "When it tells you",
    "skill": "The skill it works by",
    "limits.steps": "Model calls a run may make",
    "limits.seconds": "Seconds a run may take",
    "limits.cost": "Dollars a run may spend",
}


def job_differences(
    before: records.Job | None, after: records.Job
) -> tuple[Difference, ...]:
    """Give each field the draft changes, or the one difference `job` for a new job.

    The brief is compared by its words alone, and each limit on its own.
    """
    if before is None:
        return (Difference("job", None, after.id),)
    old, new = _fields(before), _fields(after)
    return tuple(
        Difference(name, old.get(name), value)
        for name, value in new.items()
        if old.get(name) != value
    )


def changed_names(differences: Sequence[Difference]) -> tuple[str, ...]:
    """Give the names of the fields that differ, each limit under `limits`."""
    names = (difference.field.split(".")[0] for difference in differences)
    return tuple(dict.fromkeys(names))


def save_lines(
    before: records.Job | None, after: records.Job, differences: Sequence[Difference]
) -> tuple[records.MarkedText, ...]:
    """Give the lines a save's challenge says: the job set up, or what changes in it."""
    if before is None:
        lines = [
            marked(
                f"Set up the new job {after.id}. Each run of it does this:", "harness"
            ),
            after.brief,
        ]
        shown = _fields(after)
        lines.extend(
            marked(f"{_LABELS[name]}: {_text(name, shown[name])}.", "harness")
            for name in _LABELS
            if shown.get(name) not in (None, [], False)
        )
        return tuple(lines)
    lines = [marked(f"Change the job {after.id}:", "harness")]
    for difference in differences:
        lines.append(_difference_line(difference))
        if difference.field == "brief":
            lines.append(after.brief)
    return tuple(lines)


def job_draft_record(
    shown: tuple[str, str, str],
    drafted: tuple[records.Job, str | None],
    before: records.Job | None,
    check: records.Check | None,
) -> records.JobDraft:
    """Give the draft as the link shows it, with what saving it will take.

    `shown` is the draft's id, its hash and when it was made. `drafted` is
    the job as it would be, and the hash of the job it replaces, None for a
    new one. `before` is the job of its id in force now, which it is
    compared with: when that is not the one it replaces, a save is refused.
    `check` is its drafted check, None until it is drafted and for a
    coding job. Its strength is given only once its planted cases were
    tried.
    """
    draft_id, draft_hash, made_at = shown
    job, replaces = drafted
    differences = job_differences(before, job)
    level = level_of(JOB_EDIT_LEVELS["job.save"], differences, {}).level
    tried = check is not None and check.measured != "none"
    return records.JobDraft(
        draft=draft_id,
        draft_hash=draft_hash,
        job=job,
        replaces=replaces,
        changed=() if before is None else changed_names(differences),
        check_text=None if check is None else check.text,
        first_look_script=None if job.first_look is None else job.first_look.script,
        planted=() if check is None else check.planted,
        strength=check.strength if tried and check is not None else None,
        from_chat=None,
        level=level,
        made_at=made_at,
    )


def _fields(job: records.Job) -> dict[str, JsonValue]:
    # The job's fields in the record's order, the brief by its words and
    # each limit on its own.
    wire = to_wire(job)
    assert isinstance(wire, dict)
    fields: dict[str, JsonValue] = {}
    for name, value in wire.items():
        if name == "brief":
            fields[name] = job.brief.text
        elif name == "limits" and isinstance(value, dict):
            fields.update({f"limits.{k}": v for k, v in value.items()})
        elif name not in _NOT_COMPARED:
            fields[name] = value
    return fields


def _difference_line(difference: Difference) -> records.MarkedText:
    name = difference.field
    if name == "brief":
        return marked("What each run of it does changes to:", "harness")
    before, after = _text(name, difference.before), _text(name, difference.after)
    return marked(f"{_LABELS[name]}: {before} now, {after} after.", "harness")


def _text(name: str, value: JsonValue) -> str:
    # A value in a harness line. Each is a short form the jobs file
    # checked: a time, a day, a mode, an address, a tool's or branch's name.
    if name == "limits.cost":
        return "no limit" if value is None else f"${_dollars(value)}"
    if name == "days" and value is None:
        return "every day"
    if name == "first_look" and isinstance(value, dict):
        return _first_look_text(value)
    if value is None or value == []:
        return "none"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return ", ".join(str(item) for item in value)
    return str(value)


def _first_look_text(look: JsonObject) -> str:
    addresses = look.get("addresses")
    if isinstance(addresses, list) and addresses:
        return "a change at " + ", ".join(str(item) for item in addresses)
    return "a script"


def _dollars(micro: JsonValue) -> str:
    if not isinstance(micro, int):
        return str(micro)
    return f"{micro / 1_000_000:.6f}".rstrip("0").rstrip(".")
