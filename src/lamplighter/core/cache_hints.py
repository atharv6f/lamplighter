"""Where a request marks the points the provider may store everything before. Pure.

The provider reads what it stored for a twentieth of the normal price, and
only while it still keeps it. So each request marks the points a later
request is likely to start with, and says how long each is worth keeping.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta

from lamplighter.core.event_types import MODEL_REQUEST
from lamplighter.ports import USER_MESSAGE, CacheHint, Event, KeptFor

_FIVE_MINUTES = timedelta(minutes=5)
_AN_HOUR = timedelta(hours=1)


def hints_for(
    most_hints: int,
    system: tuple[int, int],
    message_count: int,
    kept_for: tuple[KeptFor, KeptFor],
) -> tuple[CacheHint, ...]:
    """Give the hints of a request, by how many the model's profile allows.

    `system` is how many system texts every session shares, which come
    first, and how many there are in all. `kept_for` is how long the shared
    texts are kept, and how long the rest is.

    With one hint, the last message. With two, the last shared system text
    too, so another session starts from it, and so does this one when its
    history changes. With three, the third message from the end as well: in
    the common case that is where the request before this one ended, so the
    provider has a second place to find what it stored then. With four, the
    last system text, when the session has any of its own. A hint whose
    system text or message does not exist is left out.
    """
    shared, in_all = system
    front, history = kept_for
    wanted: list[CacheHint] = []
    if most_hints >= 2 and shared > 0:
        wanted.append(CacheHint("system", shared - 1, front))
    if most_hints >= 4 and in_all > shared:
        wanted.append(CacheHint("system", in_all - 1, history))
    if most_hints >= 3 and message_count >= 3:
        wanted.append(CacheHint("message", message_count - 3, history))
    if most_hints >= 1 and message_count > 0:
        wanted.append(CacheHint("message", message_count - 1, history))
    return tuple(wanted)


def worth_keeping(events: Sequence[Event]) -> tuple[KeptFor, KeptFor]:
    """Give how long to keep the shared system texts, and the rest of the request.

    An hour costs 60% more to write than five minutes, so it is asked for
    only where it is likely to be read after the five minutes are over. The
    shared texts of a chat are, by its next message or by the next chat. Its
    history is once the session has shown it: after its first pause that five
    minutes were too short for and an hour is not. At that point all of it
    must be written again anyway, so asking for the hour then loses nothing
    that was stored. A job runs once and ends, so nothing of it is.
    """
    history: KeptFor = "an_hour" if _has_paused(events) else "five_minutes"
    front: KeptFor = "an_hour" if _is_chat(events) else history
    return front, history


def _is_chat(events: Sequence[Event]) -> bool:
    # Only a message you typed names the channel it came by.
    return any(
        event.type == USER_MESSAGE and event.payload.get("channel") is not None
        for event in events
    )


def _has_paused(events: Sequence[Event]) -> bool:
    # What a call stored is kept from the call's start. The newest event
    # before the next call, such as your message, says how long it waited.
    asked_at: str | None = None
    newest = ""
    for event in events:
        if event.type == MODEL_REQUEST:
            if asked_at is not None and _too_long_for_five_minutes(asked_at, newest):
                return True
            asked_at = event.at
        newest = event.at
    return asked_at is not None and _too_long_for_five_minutes(asked_at, newest)


def _too_long_for_five_minutes(asked_at: str, newest: str) -> bool:
    waited = datetime.fromisoformat(newest) - datetime.fromisoformat(asked_at)
    return _FIVE_MINUTES < waited <= _AN_HOUR
