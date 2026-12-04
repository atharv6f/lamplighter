"""Which saved events hold text you did not type."""

from lamplighter.core.event_types import TOOL_RESULT
from lamplighter.core.user_message import is_outside
from lamplighter.ports import RUN_STARTED, USER_MESSAGE, Event


def holds_outside_text(event: Event) -> bool:
    """Say whether an event holds text you did not type.

    That is a tool result marked tainted, a message that is not your own
    words, such as one you forwarded, a repair's first message, which the
    model reads with the last attempt's reply and its check's evidence, or
    the start of a run that lists connector tools from its first request,
    as a job's does.
    """
    if event.type == USER_MESSAGE:
        return is_outside(event.payload) or event.payload.get("repair") is not None
    if event.type == RUN_STARTED:
        return bool(event.payload.get("preloaded_sets"))
    return event.type == TOOL_RESULT and event.payload.get("tainted") is True
