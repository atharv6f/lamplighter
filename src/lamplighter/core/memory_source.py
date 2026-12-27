"""Where a memory came from, as lines for you to read, from its session's log. Pure."""

from collections.abc import Sequence

from lamplighter.core.event_types import TOOL_INTENT, USER_MESSAGE
from lamplighter.core.memory_text import normal
from lamplighter.core.taint import holds_outside_text
from lamplighter.core.user_message import outside_words
from lamplighter.ports import RUN_STARTED, Event, MemoryItem

# How much of the outside text before a tainted fact is shown.
MOST_OUTSIDE_CHARS = 300


def source_lines(item: MemoryItem, events: Sequence[Event]) -> tuple[str, ...]:
    """Give the message that holds the item's quote, and the outside text before it.

    `events` are the log of the item's session. Only an item a `remember`
    call made has a source in the log. The texts are as saved: the caller
    escapes them for the terminal.
    """
    if item.via != "remember" or item.reply_seq is None:
        return ()
    before = [event for event in events if event.seq < item.reply_seq]
    lines = [_said_line(item.quote, before)]
    if item.tainted:
        lines.append(_outside_line(before))
    return tuple(lines)


def _said_line(quote: str | None, before: Sequence[Event]) -> str:
    if quote is None:
        return "Said: no quote was given."
    said = _message_with(quote, before)
    if said is None:
        return "Said: no message of theirs before the call holds the quote."
    return f"Said: {said.payload.get('text')}"


def said_in(item: MemoryItem, events: Sequence[Event]) -> str | None:
    """Give the event id of your message that holds the item's quote, or None.

    `events` are the log of the item's session.
    """
    if item.quote is None or item.reply_seq is None:
        return None
    before = [event for event in events if event.seq < item.reply_seq]
    said = _message_with(item.quote, before)
    return None if said is None else said.event_id


def _message_with(quote: str, before: Sequence[Event]) -> Event | None:
    wanted = normal(quote)
    for event in reversed(before):
        text = event.payload.get("text")
        own = event.type == USER_MESSAGE and event.payload.get("outside") is not True
        if own and isinstance(text, str) and wanted in normal(text):
            return event
    return None


def outside_text(item: MemoryItem, events: Sequence[Event]) -> str | None:
    """Give the newest outside text before a tainted item's reply, whole, or None.

    `events` are the log of the item's session. An item that came after no
    outside text, or that no `remember` call made, has none. A tainted
    item whose log holds no outside text before it gives an empty text,
    as the terminal's line says "none found".
    """
    if not item.tainted or item.via != "remember" or item.reply_seq is None:
        return None
    before = [event for event in events if event.seq < item.reply_seq]
    last = _last_outside(before)
    return "" if last is None else _text_of(last)


def _outside_line(before: Sequence[Event]) -> str:
    last = _last_outside(before)
    if last is None:
        return "Outside text before it: none found in the log."
    shown = _text_of(last)[:MOST_OUTSIDE_CHARS]
    return f"Outside text before it: {_kind(last, before)}: {shown}"


def _last_outside(before: Sequence[Event]) -> Event | None:
    tainting = [event for event in before if holds_outside_text(event)]
    return tainting[-1] if tainting else None


def _text_of(event: Event) -> str:
    if event.type == USER_MESSAGE:
        # Your own words can come with those of a fact from outside.
        return outside_words(event.payload)
    text = event.payload.get("text")
    if event.type == RUN_STARTED:
        # A run that starts with sets loaded holds their servers' words.
        sets = event.payload.get("preloaded_sets")
        text = f"the sets {', '.join(map(str, sets))}" if isinstance(sets, list) else ""
    return text if isinstance(text, str) else ""


def _kind(event: Event, before: Sequence[Event]) -> str:
    # A tool result names its tool through the intent it answers.
    intent = next((each for each in before if each.event_id == event.cause), None)
    if intent is not None and intent.type == TOOL_INTENT:
        return f"the result of {intent.payload.get('name')}"
    return event.type
