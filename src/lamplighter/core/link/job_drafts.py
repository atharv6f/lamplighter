"""A job's draft as the owner link gives it: what it changes, what a save says. Pure.

A draft is compared with the saved job it changes as the link shows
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

# A job's fields that say nothing it does: which it is, where it was set up,
# where it stands and when it is due. What it was told is compared as its
# brief, which is all of it. Whether it is kept on this Mac follows from the
# rest, and what a save would send out is said by `sends_out`.
_NOT_COMPARED = frozenset(
    {"id", "job_hash", "from_chat", "next_due", "told", "standing", "kept_here"}
)
# The fields whose value is words of the job's own, or a name others gave a place. A
# line in the harness's words can't hold them, so they get lines of their own.
_OWN_WORDS = {
    "name": "Its name changes to:",
    "brief": "What each run of it does changes to:",
    "until.words": "It is over when this holds:",
    "sends": "It sends to these places by itself. You won't see a message first:",
}
# An artifact's id says nothing to you, and only undoing a change gives a job one here.
_KEEPS_AGAIN = "It keeps the page or sheet it had up to date again."
_LAID_OUT_AGAIN = "Its page is laid out as it was."
_NO_MORE = {
    "until.words": "No words say when it is over any more.",
    "sends": "It sends nothing by itself any more.",
    "keeps": "It keeps no page or sheet up to date any more.",
}
SENDS_OUT = "What this job has done on this Mac goes to that model."
_LABELS = {
    "times": "Its times",
    "days": "Its days",
    "every_minutes": "Every so many minutes",
    "once": "Once, at",
    "starts": "What starts it",
    "zone": "The zone of its times",
    "reply_place": "Where its result goes",
    "read_outside": "Starts as having read outside text",
    "catch_up_hours": "Hours an occurrence may still run late",
    "wait_hours": "Hours a run waits on a question",
    "enabled": "On",
    "paused_until": "Paused until",
    "until.date": "Its last day",
    "ended_at": "Ended",
    "model": "The model it runs on",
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
    """Give each field the draft changes, or the difference `job` for a new job.

    A new job that sends by itself has the difference `sends` too. The brief is
    compared by its words alone, and each limit on its own.
    """
    if before is None:
        sends = _fields(after).get("sends")
        by_itself = (Difference("sends", None, sends),) if sends else ()
        return (Difference("job", None, after.id), *by_itself)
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
    before: records.Job | None,
    after: records.Job,
    differences: Sequence[Difference],
    sends_out: bool,
) -> tuple[records.MarkedText, ...]:
    """Give the lines a save's challenge says: the job set up, or what changes in it.

    With `sends_out`, the last line says that words kept on this Mac go to the
    job's model.
    """
    if before is None:
        lines = [
            marked(
                f"Set up the new job {after.id}. Each run of it does this:", "harness"
            ),
            after.brief,
            *_own_words("until.words", after),
            *_own_words("sends", after),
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
        lines.extend(_own_words(difference.field, after)[1:])
    changed = set(changed_names(differences))
    if changed - {"layout"} and "sends" not in changed:
        # What else changes may change what those people are told. How the job's page
        # is laid out never does.
        lines.extend(_own_words("sends", after))
    if sends_out:
        lines.append(marked(SENDS_OUT, "harness"))
    return tuple(lines)


def job_draft_record(
    shown: tuple[str, str, str],
    drafted: tuple[records.Job, str | None],
    before: records.Job | None,
    check: records.Check | None,
    sends_out: bool,
) -> records.JobDraft:
    """Give the draft as the link shows it, with what saving it will take.

    `shown` is the draft's id, its hash and when it was made. `drafted` is
    the job as it would be, and the hash of the job it replaces, None for a
    new one. `before` is the saved job of its id, which it is
    compared with: when that is not the one it replaces, a save is refused.
    `check` is its drafted check, None until it is drafted and for a
    coding job. Its strength is given only once its planted cases were
    tried. `sends_out` says that a save sends words kept on this Mac to another
    model.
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
        before=before,
        check_text=None if check is None else check.text,
        first_look_script=None if job.first_look is None else job.first_look.script,
        planted=() if check is None else check.planted,
        strength=check.strength if tried and check is not None else None,
        from_chat=None,
        sends_out=sends_out or None,
        level=level,
        made_at=made_at,
    )


def _fields(job: records.Job) -> dict[str, JsonValue]:
    # The job's fields in the record's order, the brief by its words, and
    # each limit and each half of its end on its own.
    wire = to_wire(job)
    assert isinstance(wire, dict)
    fields: dict[str, JsonValue] = {}
    for name, value in wire.items():
        if name == "brief":
            fields[name] = job.brief.text
        elif name == "limits" and isinstance(value, dict):
            fields.update({f"limits.{k}": v for k, v in value.items()})
        elif name == "until":
            until = value if isinstance(value, dict) else {}
            fields["until.date"] = until.get("date")
            fields["until.words"] = until.get("words")
        elif name == "starts" and _one_by_clock(job.starts):
            # One start by the clock is said by the older fields.
            continue
        elif name not in _NOT_COMPARED:
            fields[name] = value
    return fields


def _one_by_clock(starts: Sequence[records.JobStart] | None) -> bool:
    if starts is None or len(starts) != 1:
        return False
    return not isinstance(starts[0], records.EmailStart)


def _own_words(name: str, job: records.Job) -> tuple[records.MarkedText, ...]:
    # The line that says what follows, then the words as the job's own are
    # marked. Nothing for a field that is not words, or that the job has none in.
    if name == "sends" and job.sends:
        places = (marked(_place_text(each), "outside") for each in job.sends)
        return marked(_OWN_WORDS[name], "harness"), *places
    words = {
        "name": job.name,
        "brief": job.brief.text,
        "until.words": None if job.until is None else job.until.words,
    }.get(name)
    if words is None:
        return ()
    return marked(_OWN_WORDS[name], "harness"), marked(words, job.brief.source)


def _place_text(place: records.JobSend) -> str:
    # The place's id stands beside its name, since a name can be another's too. An
    # address has no other name.
    times = f"at most {place.most} in a run"
    shown = place.to if place.name == place.to else f"{place.name} ({place.to})"
    return f"{shown}, with {place.tool}, {times}"


def _difference_line(difference: Difference) -> records.MarkedText:
    name = difference.field
    if name in _OWN_WORDS and difference.after is not None:
        return marked(_OWN_WORDS[name], "harness")
    if name == "keeps" and difference.after is not None:
        return marked(_KEEPS_AGAIN, "harness")
    if name == "layout":
        return marked(_LAID_OUT_AGAIN, "harness")
    if name in _NO_MORE:
        return marked(_NO_MORE[name], "harness")
    before, after = _text(name, difference.before), _text(name, difference.after)
    return marked(f"{_LABELS[name]}: {before} now, {after} after.", "harness")


def _text(name: str, value: JsonValue) -> str:
    # A value in a harness line. Each is a short form that was checked when
    # the job was saved: a time, a day, a mode, an address, a tool's or
    # a branch's name.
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
    if name == "starts" and isinstance(value, list):
        return "; ".join(map(_start_text, value))
    if isinstance(value, list):
        return ", ".join(str(item) for item in value)
    return str(value)


def _start_text(start: JsonValue) -> str:
    match start:
        case {"kind": "times", "times": [*times], "days": [*days]}:
            return f"at {', '.join(map(str, times))} on {', '.join(map(str, days))}"
        case {"kind": "every", "minutes": minutes}:
            return f"every {minutes} minutes"
        case {"kind": "once", "at": at}:
            return f"once, at {at}"
        case {"kind": "email", "account": account, "senders": [*senders]}:
            whose = ", ".join(map(str, senders)) or "anyone"
            return f"when new email from {whose} comes into {account}"
        case _:
            return "in another way"


def _first_look_text(look: JsonObject) -> str:
    addresses = look.get("addresses")
    if isinstance(addresses, list) and addresses:
        return "a change at " + ", ".join(str(item) for item in addresses)
    return "a script"


def _dollars(micro: JsonValue) -> str:
    if not isinstance(micro, int):
        return str(micro)
    return f"{micro / 1_000_000:.6f}".rstrip("0").rstrip(".")
