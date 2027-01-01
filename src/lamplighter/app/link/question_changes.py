"""What you changed in an open question: checked, and given the hash of your version.

The app writes each new value as a text, in the form the question names for
it. Here it becomes a value of the kind the call held, and is held against
the tool's own schema, so a yes is never taken to a call its tool would
turn down for its form.
"""

import json
from collections.abc import Sequence

from lamplighter.core.changed_call import form_of, your_version
from lamplighter.core.link import SessionFold
from lamplighter.ports import ChangedCall, JsonValue
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

_YES_NO: dict[str, bool] = {"true": True, "false": False}


def changes_in(
    fold: SessionFold, changes: Sequence[records.CallChanges]
) -> tuple[ChangedCall, ...] | Refusal:
    """Give your changes as they are saved, or say what of them does not fit."""
    found: dict[int, ChangedCall] = {}
    for change in changes:
        read = _change_in(fold, change)
        if isinstance(read, str):
            return _does_not_fit(read)
        if read.call_index in found:
            return _does_not_fit("one change is named twice")
        found[read.call_index] = read
    if len(found) == _calls_asked(fold) and all(
        each.left_out for each in found.values()
    ):
        return _does_not_fit("every one of them is left out")
    # One that changes nothing is none, so its yes is a yes to what was shown.
    return tuple(
        each for each in found.values() if each != ChangedCall(each.call_index, {})
    )


def _calls_asked(fold: SessionFold) -> int:
    question = fold.question
    return 0 if question is None else 1 + len(question.also or ())


def _change_in(fold: SessionFold, change: records.CallChanges) -> ChangedCall | str:
    steps = {f"{fold.session_id}/{seq}/{at}": (seq, at) for seq, at in fold.may_change}
    place = steps.get(change.step)
    if place is None:
        return "it names no change of this question that can be changed"
    if change.leave_out:
        if change.arguments or change.account is not None:
            return "one that is left out has nothing else to change"
        return ChangedCall(place[1], {}, left_out=True)
    call, may = fold.may_change[place]
    before = call.arguments or {}
    arguments: dict[str, JsonValue] = {}
    for each in change.arguments:
        form = form_of(before.get(each.name))
        value = None if form is None else _value(each.text, form)
        if value is None:
            return f"{each.name} cannot be changed to that"
        if value != before[each.name]:
            arguments[each.name] = value
    changed = ChangedCall(place[1], arguments, change.account)
    version = your_version(call, may, changed)
    return version if isinstance(version, str) else changed


def _value(text: str, form: records.ArgumentForm) -> JsonValue:
    # None for a text that is not written in the form.
    match form:
        case "text":
            return text
        case "lines":
            return [line.strip() for line in text.splitlines() if line.strip()]
        case "yes_no":
            return _YES_NO.get(text)
        case "number":
            return _number(text)


def _number(text: str) -> int | float | None:
    try:
        value: object = json.loads(text)
    except ValueError:
        return None
    # JSON's reader takes `NaN` and `Infinity`, which no saved record holds.
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return value if abs(value) < float("inf") else None


def _does_not_fit(why: str) -> Refusal:
    return refusal("changes_do_not_fit", f"Your changes do not fit: {why}.")
