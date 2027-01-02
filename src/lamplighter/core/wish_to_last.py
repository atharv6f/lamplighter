"""What your words show of a wish about a job that may be meant once or always. Pure.

Someone who says "leave out the ferries" of a job's result may mean this time or every
time. A model takes it for one of the two and doesn't say so. Words can't show
everything, so this only makes a model look at its work once more.
"""

import re
from collections.abc import Sequence

from lamplighter.core.event_types import TOOL_INTENT
from lamplighter.core.user_message import about_of
from lamplighter.ports import USER_MESSAGE, Event, is_job_id

LOOK_AT_JOBS = "look_at_jobs"
# A wish to have something another way, where a sentence starts.
_ANOTHER_WAY = re.compile(
    r"(?:^|[.!?\n])\W*(?:(?:please|can you|could you|no|ok(?:ay)?|good|thanks)[\s,.]+)*"
    r"(?:leave\b.*\bout\b|leave out|skip|drop|ignore|without|only|just"
    r"|don['’]?t (?:include|show|mention|list)|(?:a (?:bit|little) |much )?"
    r"(?:shorter|longer|briefer|simpler|fewer|less|more)|add|include|make it|keep it"
    r"|put|sort|group|order|write it|give it|as an? |in [a-z]+[.!]?$)",
    re.IGNORECASE,
)
# What says for how long a wish holds: for good, or for now.
_SAYS_HOW_LONG = re.compile(
    r"\b(?:from now on|from \w+ on|always|never|every|each|any ?more|no longer|stop"
    r"|going forward|in (?:the )?future|for good|until|next time|usually"
    r"|once|this time|for now|right now|today(?:['’]s)?|tonight|this one)\b",
    re.IGNORECASE,
)
# Longer words say more than how to have it, and may hold a text from elsewhere.
_MOST_WORDS = 12


def may_mean_once_or_always(wish: str) -> bool:
    """Say whether the words ask for something another way, and not for how long."""
    return (
        len(wish.split()) <= _MOST_WORDS
        and _ANOTHER_WAY.search(wish) is not None
        and _SAYS_HOW_LONG.search(wish) is None
    )


def job_spoken_of(events: Sequence[Event]) -> str | None:
    """Give the id of the job your newest message is likely about, or None.

    That is the one whose page it was typed on, or the last one the chat looked at
    since the message before it.
    """
    messages = 0
    for event in reversed(events):
        if event.type == TOOL_INTENT and event.payload.get("name") == LOOK_AT_JOBS:
            kind, _, job = str(event.payload.get("target")).partition(":")
            # A model may have called for any text, and the harness writes this one in
            # its own note.
            if kind == "job" and is_job_id(job):
                return job
        if event.type == USER_MESSAGE:
            about = about_of(event.payload)
            if messages == 0 and about is not None and about.kind == "job":
                return about.id
            messages += 1
            if messages == 2:
                return None
    return None
