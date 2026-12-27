"""What was said and read in a session, for the checks on days and questions. Pure."""

import json
from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, datetime, tzinfo

from lamplighter.core.asking_checks import Heard, wrong_dates, wrong_days
from lamplighter.core.harness_texts import WRONG_DAY_AGAIN, WRONG_MOMENT_AGAIN
from lamplighter.core.policy import WRONG_DAY, WRONG_MOMENT, Decision
from lamplighter.core.reminder_checks import SET_REMINDER, wrong_moment
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import CallRecord, RunView
from lamplighter.core.shared_words import words_of
from lamplighter.ports import Event, JsonObject, JsonValue, ToolEntry


def heard_in(
    events: Sequence[Event],
    view: RunView,
    spec: RunSpec,
    now: datetime,
    zone: tzinfo | None,
) -> Heard:
    """Give what the model was told and has read, and the day where you are.

    `zone` is None when it is not known where you are, and the day is then
    the one in UTC.
    """
    words = words_of(events, view, spec)
    newest = view.your_words[-1][1] if view.your_words else ""
    today = now.astimezone(zone or UTC).date()
    return Heard(newest, (*words.shared, *words.private), today)


def wrong_day_refusal(
    arguments: JsonObject,
    entry: ToolEntry,
    view: RunView,
    heard: Callable[[], Heard],
) -> Decision | None:
    """Refuse a change off this Mac that names a day that looks wrong.

    In one that only you see, that is a date beside another day's name. In one
    others will see, it is also a day that nobody named. Once in a run for the
    same day: the check may be wrong, so the day given again goes on. `heard` is
    called only for such a change, as it reads the whole session.
    """
    if entry.action_class == "read" or not entry.outward:
        return None
    text = "\n".join(_texts(arguments))
    if entry.seen_by_others:
        wrong = wrong_days(text, heard())
    else:
        wrong = wrong_dates(text, heard().today)
    if wrong is None or any(_says(call, wrong) for call in view.calls):
        return None
    return Decision("deny", WRONG_DAY, wrong)


def wrong_moment_refusal(
    arguments: JsonObject,
    entry: ToolEntry,
    view: RunView,
    heard: Callable[[], Heard],
) -> Decision | None:
    """Refuse a reminder whose day does not fit the words that say when.

    Once in a run for the same reminder, since the check may be wrong: people
    write a day in more ways than it knows.
    """
    if entry.spec.name != SET_REMINDER:
        return None
    wrong = wrong_moment(arguments, heard())
    title = arguments.get("title")
    if wrong is None or any(_was_told(call, title) for call in view.calls):
        return None
    return Decision("deny", WRONG_MOMENT, wrong)


def _was_told(call: CallRecord, title: JsonValue) -> bool:
    name, form, arguments = call.key
    if name != SET_REMINDER or form != "json":
        return False
    same = json.loads(arguments).get("title") == title
    return same and (call.result or "").endswith(WRONG_MOMENT_AGAIN)


def _says(call: CallRecord, wrong: str) -> bool:
    told = call.result or ""
    return told.endswith(WRONG_DAY_AGAIN) and wrong in told


def _texts(value: JsonValue) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for each in value.values():
            yield from _texts(each)
    elif isinstance(value, list):
        for each in value:
            yield from _texts(each)
