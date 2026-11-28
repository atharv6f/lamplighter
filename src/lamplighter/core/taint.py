"""Which saved events hold text you did not type."""

from lamplighter.core.event_types import TOOL_RESULT
from lamplighter.core.user_message import is_outside
from lamplighter.ports import USER_MESSAGE, Event


def holds_outside_text(event: Event) -> bool:
    """Say whether an event holds text you did not type.

    That is a tool result marked tainted, or a message that is not your own
    words, such as one you forwarded.
    """
    if event.type == USER_MESSAGE:
        return is_outside(event.payload)
    return event.type == TOOL_RESULT and event.payload.get("tainted") is True
