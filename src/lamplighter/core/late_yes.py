"""A yes given hours after its question: what it was for is looked at first.

A question can wait until the next morning, and what it was about may have
moved on by then: the mail you agreed to send may have had an answer in the
night. Code cannot tell that for every tool, so the model looks. Its call is
not run on such a yes. It is told to look, and to make the same call again
if that still makes sense. The yes then holds for that one call, byte for
byte, so you are not asked twice, and any other call asks you anew.
"""

from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta

from lamplighter.core.event_types import TOOL_INTENT, TOOL_RESULT
from lamplighter.ports import Action, ActionClass, Event

# From when a yes is late. Within a working day you still know what you were
# asked, and what was asked about has had little time to change.
LATE_AFTER = timedelta(hours=6)
# The changes nothing can take back once they are made.
_NOT_TAKEN_BACK: tuple[ActionClass, ...] = ("irreversible", "external_message")


def looked_at_first(action: Action, asked_at: str, now: datetime) -> bool:
    """Say whether a call you said yes to is looked at again before it runs.

    Only a change that others see, or that can't be taken back, is. A change
    to your own files is compared with what the question showed when it is
    planned, and can be undone.
    """
    final = action.seen_by_others or action.action_class in _NOT_TAKEN_BACK
    return final and now - datetime.fromisoformat(asked_at) >= LATE_AFTER


def late_yeses(run: Sequence[Event]) -> Iterable[str]:
    """Give the questions of the open run whose late yes no call has used yet.

    Each is given by its `approval_id`. The next call made on the yes uses it
    up, whether it runs or is refused, so the yes never lets a second one run.
    """
    unused: dict[str, None] = {}
    for event in run:
        approval_id = event.payload.get("approval_id")
        if not isinstance(approval_id, str):
            continue
        if event.type == TOOL_RESULT and event.payload.get("harness") == "late_yes":
            unused[approval_id] = None
        elif event.type in (TOOL_INTENT, TOOL_RESULT):
            unused.pop(approval_id, None)
    return unused
