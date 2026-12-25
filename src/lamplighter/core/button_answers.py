"""What answers a question on a channel with buttons, and the notices of what does not.

On such a channel a question is answered by a press, or by its code when
only the code will do. A typed yes or no is not taken: a slip of the thumb
must not run an action, and the notice says to use the buttons.
"""

from collections.abc import Sequence
from typing import Literal

from lamplighter.core.event_types import (
    APPROVAL_ANSWERED,
    APPROVAL_EXPIRED,
    APPROVAL_SUPERSEDED,
)
from lamplighter.core.policy import STANDING_CHANGE, TAINTED_STANDING
from lamplighter.ports import (
    ActionClass,
    CodeReason,
    Event,
    Inbound,
    InboxEntry,
    approval_code,
)

# The channels that show a question with buttons to press.
BUTTON_CHANNELS = ("telegram",)
TYPED_NOTICE = "Use the buttons. The question is still open."
_NOTHING = "This press changed nothing."
NOT_OPEN_NOTICE = f"That question is not open. {_NOTHING}"
NOT_OPEN_ANSWER = "That question is not open. Your answer changed nothing."
NO_PROOF_NOTICE = (
    "That yes came without a proof this service takes now, so it changed"
    " nothing. The question is still open."
)
# The kinds of change no undo puts back.
CANNOT_UNDO: tuple[ActionClass, ...] = ("irreversible", "external_message")

# Why a message was used up without being taken as an answer.
type NotTaken = Literal["closed", "typed", "needs_code", "late", "no_proof"]


def code_reason_of(
    action_class: ActionClass, rule_id: str, steered: bool, press_is_enough: bool
) -> CodeReason | None:
    """Give why only the question's code may say yes to it, or None when a press may.

    An action that cannot be undone, one others can see from a session that
    read outside text, and a job, are not left to one press. `steered` says
    the call is seen by others and from such a session, whatever rule
    asked: a table's ask is no safer than its allow. Outside text comes
    first, since it is the graver reason. `press_is_enough` is the plan's
    word that one press on a page does the same, which counts for nothing
    once the session has read outside text.
    """
    if steered or rule_id == TAINTED_STANDING:
        return "outside_text"
    if press_is_enough:
        return None
    if rule_id == STANDING_CHANGE:
        return "standing_change"
    if action_class in CANNOT_UNDO:
        return "cannot_undo"
    return None


def has_buttons(row: InboxEntry) -> bool:
    """Say whether the row came from a channel that shows questions with buttons."""
    return row.inbound.channel in BUTTON_CHANNELS


def is_code(row: InboxEntry, approval_id: str) -> bool:
    """Say whether the row is a message whose text is the question's code.

    It is compared as text with the four ASCII digits, so no other digits
    count, as `int()` would let them. Whether it is your own words is the
    caller's to check.
    """
    typed = row.inbound.text.strip(" \t")
    return row.inbound.kind == "message" and typed == approval_code(approval_id)


def is_typed_yes_or_no(row: InboxEntry) -> bool:
    """Say whether the row is a message that a typed answer would be: yes or no."""
    text = row.inbound.text.strip(" \t")
    return (
        row.inbound.kind == "message"
        and text.isascii()
        and text.lower() in ("yes", "no")
    )


def needs_code_text(approval_id: str) -> str:
    """Give the notice of a yes that only the question's code can give."""
    return f"This one needs the code. Type {approval_code(approval_id)} to run it once."


def not_taken_text(
    reason: NotTaken, pressed: str | None, open_id: str | None, events: Sequence[Event]
) -> str:
    """Give the notice of a message used up as no answer.

    `pressed` is the question a press named, `open_id` the question open
    now, and `events` the session's log, which says how a closed question
    ended.
    """
    match reason:
        case "typed":
            return TYPED_NOTICE
        case "needs_code":
            if open_id is None:
                raise ValueError("only an open question needs its code")
            return needs_code_text(open_id)
        case "closed":
            return pressed_text(pressed, events)
        case "late":
            return NOT_OPEN_ANSWER
        case "no_proof":
            return NO_PROOF_NOTICE


def late_answer_text(inbound: Inbound, events: Sequence[Event]) -> str:
    """Give the notice of an answer that came for a child once it was done.

    `events` is the child's log, which says how a pressed question closed.
    """
    if inbound.kind == "approval_answer":
        return pressed_text(inbound.approval_id, events)
    return NOT_OPEN_ANSWER


def pressed_text(approval_id: str | None, events: Sequence[Event]) -> str:
    """Give the notice of a press for a question not open, from how it closed."""
    if approval_id is None:
        return NOT_OPEN_NOTICE
    for event in events:
        if event.payload.get("approval_id") != approval_id:
            continue
        if event.type == APPROVAL_ANSWERED:
            answer = event.payload.get("answer")
            return f"That question was already answered {answer}. {_NOTHING}"
        if event.type == APPROVAL_EXPIRED:
            return f"That question was already closed with no answer. {_NOTHING}"
        if event.type == APPROVAL_SUPERSEDED:
            return f"That question was already {_set_aside(event)}. {_NOTHING}"
    return NOT_OPEN_NOTICE


def _set_aside(superseded: Event) -> str:
    # A question is set aside by your message, or closed by its run's end.
    if superseded.payload.get("by") == "run_end":
        return "closed when its run ended"
    return "set aside by your message"
