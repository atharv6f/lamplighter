"""What was said and read in a session, for the checks on days and questions. Pure."""

import json
import re
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, tzinfo

from lamplighter.core.asking_checks import Heard, wrong_dates, wrong_days
from lamplighter.core.carried_over import texts_in
from lamplighter.core.connector_grant import accounts_in
from lamplighter.core.given_addresses import (
    FETCH_THE_WEB,
    is_given,
    texts_that_give,
)
from lamplighter.core.harness_texts import WRONG_DAY_AGAIN, WRONG_MOMENT_AGAIN
from lamplighter.core.policy import (
    LOOK_ELSEWHERE,
    UNKNOWN_ADDRESS,
    WRONG_DAY,
    WRONG_MOMENT,
    Decision,
)
from lamplighter.core.private_detail import details_in
from lamplighter.core.reminder_checks import SET_REMINDER, wrong_moment
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import CallRecord, RunView
from lamplighter.core.shared_words import words_of
from lamplighter.ports import Event, JsonObject, JsonValue, ToolEntry

# The arguments that say who a message goes to.
_TO_WHOM = ("to", "cc", "bcc", "attendees", "attendeeEmails")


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
    text = "\n".join(texts_in(arguments))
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


def unknown_address_refusal(
    arguments: JsonObject,
    entry: ToolEntry,
    spec: RunSpec,
    heard: Callable[[], Heard],
) -> Decision | None:
    """Refuse a message to an address that nobody gave and nothing said.

    A model can make up an address that looks right, and a wrong one reaches
    a stranger. The addresses of your own accounts are known. `heard` is called
    only for a call that names one, as it reads the whole session.
    """
    if entry.action_class == "read" or not entry.outward:
        return None
    named = [text for key in _TO_WHOM for text in texts_in(arguments.get(key))]
    if not any("@" in text for text in named):
        return None
    own = [each.address or "" for each in accounts_in(spec.connector_sets)]
    known = "\n".join((*own, *heard().texts)).casefold()
    for text in named:
        for detail in details_in(text):
            if detail.kind == "email" and not _names(known, detail.text.casefold()):
                return Decision("deny", UNKNOWN_ADDRESS, detail.text)
    return None


def look_elsewhere_refusal(
    arguments: JsonObject, entry: ToolEntry, spec: RunSpec, events: Sequence[Event]
) -> Decision | None:
    """Refuse a look a page that the check doesn't name and none of its pages gives.

    A look knows what you wrote in your chat. Words planted on a page could have it
    open an address made of those, which would carry them out with nobody asked.
    """
    if spec.look is None or entry.spec.name != FETCH_THE_WEB:
        return None
    address = str(arguments.get("url"))
    if is_given(address, texts_that_give(events, spec.look.pages)):
        return None
    return Decision("deny", LOOK_ELSEWHERE, address)


def _names(known: str, address: str) -> bool:
    # Whole, so that `ra@example.com` is not found in `mira@example.com`,
    # nor `mira@example.com` in `mira@example.com.elsewhere.example`.
    edge = r"[\w.%+-]"
    return (
        re.search(rf"(?<!{edge}){re.escape(address)}(?![\w-]|\.\w)", known) is not None
    )
