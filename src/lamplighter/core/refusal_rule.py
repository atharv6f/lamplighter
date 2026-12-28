"""The rule for a tool that refuses a model's calls again and again.

The repeat rule sees only calls that are the same. A model that is refused
often changes its call a little each time, and each try can take minutes, so
these are counted by the tool and not by the call.

A refusal is a call that did nothing because of how it was written, or because
a rule forbids it: its arguments did not fit, or the tool turned it down. A
tool that ran and failed is none, nor is a page or a file that isn't there: the
next one may be. Your No is none, nor is a question that waits, expires or makes
way for your message: the tool had taken the call.

The fourth reply in a row that a tool refuses gets a note at the end of its
result, which tells the model to stop and to say what it could not do. The next
call of that tool then ends the run. Four, since the first refusal says what is
wrong, a second try can put that right, a third can follow a new look at the
thing itself, and a fourth can go another way. Each later one is told what the
model has been told before.

The count begins again when the run gets on: the tool takes a call, another tool
changes something, you write a message, or the run moves to another model. A note
from before that is no longer shown to the model. A call that never got to its
tool, such as one too many in a reply, counts for nothing.
"""

from collections.abc import Sequence

from lamplighter.core.event_types import ROUTE_DECIDED
from lamplighter.core.refusal import is_refusal
from lamplighter.core.run_view import RunView
from lamplighter.core.user_message import is_typed
from lamplighter.ports import RUN_STARTED, USER_MESSAGE, Event, JsonObject

REFUSALS_IN_A_ROW = 4


def notes_hold_after(events: Sequence[Event]) -> int:
    """Give the seq of the newest event that ended every count before it.

    A model told to stop in an earlier run, or before you wrote again, may try
    again now, and so may a stronger one the run moved to.
    """
    return next(
        (
            event.seq
            for event in reversed(events)
            if event.type in (RUN_STARTED, ROUTE_DECIDED)
            or (event.type == USER_MESSAGE and is_typed(event.payload))
        ),
        0,
    )


def deserves_note(view: RunView, index: int, payload: JsonObject) -> bool:
    """Say whether `payload`, the result of the call at `index`, gets the note."""
    if not is_refusal(payload):
        return False
    replies = _refused_replies(view, index) | {view.calls[index].reply_seq}
    return len(replies) >= REFUSALS_IN_A_ROW


def refused_too_often(view: RunView, index: int) -> bool:
    """Say whether the call at `index` must not be run, and ends the run.

    The calls of one reply are all written before any of their results exist,
    so only earlier replies count, each once.
    """
    replies = _refused_replies(view, index) - {view.calls[index].reply_seq}
    return len(replies) >= REFUSALS_IN_A_ROW


def _refused_replies(view: RunView, index: int) -> set[int]:
    """Give the replies whose calls of this tool were refused, since it last got on."""
    since = 0 if view.route is None else view.route.seq
    if view.your_words:
        since = max(since, view.your_words[-1][0])
    tool = view.calls[index].key[0]
    found = set[int]()
    for call in reversed(view.calls[:index]):
        if call.reply_seq <= since or call.changed:
            break
        if call.key[0] != tool or call.unrun:
            continue
        if not call.refused:
            break
        found.add(call.reply_seq)
    return found
