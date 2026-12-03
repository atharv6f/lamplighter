"""Where a memory came from, as lines for you to read, from its session's log. Pure."""

from collections.abc import Sequence

from lamplighter.core.event_types import TOOL_INTENT, USER_MESSAGE
from lamplighter.core.memory_text import normal
from lamplighter.core.taint import holds_outside_text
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
    wanted = normal(quote)
    for event in reversed(before):
        text = event.payload.get("text")
        own = event.type == USER_MESSAGE and event.payload.get("outside") is not True
        if own and isinstance(text, str) and wanted in normal(text):
            return f"Said: {text}"
    return "Said: no message of theirs before the call holds the quote."


def _outside_line(before: Sequence[Event]) -> str:
    tainting = [event for event in before if holds_outside_text(event)]
    if not tainting:
        return "Outside text before it: none found in the log."
    last = tainting[-1]
    text = last.payload.get("text")
    if last.type == RUN_STARTED:
        # A run that starts with sets loaded holds their servers' words.
        sets = last.payload.get("preloaded_sets")
        text = f"the sets {', '.join(map(str, sets))}" if isinstance(sets, list) else ""
    shown = text[:MOST_OUTSIDE_CHARS] if isinstance(text, str) else ""
    return f"Outside text before it: {_kind(last, before)}: {shown}"


def _kind(event: Event, before: Sequence[Event]) -> str:
    # A tool result names its tool through the intent it answers.
    intent = next((each for each in before if each.event_id == event.cause), None)
    if intent is not None and intent.type == TOOL_INTENT:
        return f"the result of {intent.payload.get('name')}"
    return event.type
