"""Which saved events hold text you did not type, or a skill you did not write."""

from collections.abc import Iterable

from lamplighter.core.event_types import TOOL_RESULT
from lamplighter.core.user_message import has_outside_words
from lamplighter.ports import RUN_STARTED, USER_MESSAGE, Event


def holds_outside_text(event: Event) -> bool:
    """Say whether an event holds text you did not type.

    That is a tool result marked tainted, a message that is not your own words,
    such as one you forwarded, a message about a fact that came after text from
    outside, one that links such a fact or a chat with such text in it, a
    message with an image or a file, whose words you may never have read, a
    repair's first message, which the model reads with the last attempt's reply
    and its check's evidence, or the start of a run that lists connector tools
    from its first request, as a job's does, or that works in a copy marked
    tainted, which another session's outside text may have changed.
    """
    if event.type == USER_MESSAGE:
        return (
            has_outside_words(event.payload)
            or event.payload.get("repair") is not None
            or bool(event.payload.get("images"))
            or bool(event.payload.get("files"))
        )
    if event.type == RUN_STARTED:
        copy = event.payload.get("workspace")
        copy_tainted = isinstance(copy, dict) and copy.get("tainted") is True
        return bool(event.payload.get("preloaded_sets")) or copy_tainted
    return event.type == TOOL_RESULT and event.payload.get("tainted") is True


def others_skills(events: Iterable[Event]) -> frozenset[str]:
    """Give the names of the skills someone else wrote that the model was given."""
    return frozenset(
        str(event.payload["others_skill"])
        for event in events
        if event.type == TOOL_RESULT and "others_skill" in event.payload
    )


def skills_of_the_job(events: Iterable[Event]) -> frozenset[str]:
    """Give the skills that the briefs of the session's job name, as you agreed."""
    return frozenset(
        str(event.payload["skill"])
        for event in events
        if event.type == USER_MESSAGE
        and event.payload.get("job_id") is not None
        and event.payload.get("skill") is not None
    )
