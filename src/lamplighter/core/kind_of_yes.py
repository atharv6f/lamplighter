"""What a call that asks takes for a yes: a press, a touch, or a touch on the Mac only.

It is one rule for every tool, worked out from facts this repo's own code
holds about the call, and never from the model's words. What only you see and
an undo can take back does not ask at all, so it never gets here unless you
chose to be asked.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.ports import ActionClass, CodeReason, PageYes

# The kinds of change no undo puts back.
CANNOT_UNDO: tuple[ActionClass, ...] = ("irreversible", "external_message")

_GRAVEST_FIRST: tuple[CodeReason, ...] = (
    "outside_text",
    "standing_change",
    "others_see",
    "cannot_undo",
)


@dataclass(frozen=True, slots=True)
class AskedCall:
    """What the rule reads of a call that asks.

    `standing` says it sets up or changes something that goes on working
    after the chat, such as a job. `tainted` says the chat has read text from
    outside. `press_is_enough` is the plan's word that you do the same with
    one press on its own page. `only_tells` says that what it sets up only reads
    and tells you. `page_yes` is what a change on one of Lamplighter's own pages
    takes there, and None for any other call.
    """

    action_class: ActionClass
    seen_by_others: bool
    standing: bool
    tainted: bool
    press_is_enough: bool = False
    only_tells: bool = False
    page_yes: PageYes | None = None


@dataclass(frozen=True, slots=True)
class YesNeeded:
    """The yes a question takes.

    With no `reason` a press will do. With one, the yes takes a touch, or on
    a channel with no touch the question's code. `only_on_mac` says that a
    yes from the phone's channel does not count, not even with the code.
    """

    reason: CodeReason | None
    only_on_mac: bool = False


def yes_needed(call: AskedCall) -> YesNeeded:
    """Give the yes this call takes. Pure.

    What gives Lamplighter more power is said yes to on the Mac, and so is a
    thing of the Mac's own pages once a press is not enough for it. Outside
    text is named first, since it is the graver reason: a page may have
    chosen what the call does. The tool's word that a press is enough
    counts for nothing then. What only tells you takes a press all the same:
    setting one up most often starts with a look at your email, and the worst a
    page could make of it is a message you did not need.
    """
    reason = _reason(call)
    here = call.standing or call.press_is_enough or call.page_yes is not None
    return YesNeeded(reason, only_on_mac=here and reason is not None)


def strictest(reasons: Sequence[CodeReason | None]) -> CodeReason | None:
    """Give the gravest of the reasons, or None when a press will do for each."""
    return next((reason for reason in _GRAVEST_FIRST if reason in reasons), None)


def _reason(call: AskedCall) -> CodeReason | None:
    if call.only_tells:
        return None
    if call.page_yes is not None:
        # The page's own rule, also after outside text: your newest message was
        # read again by itself first, and it asks for just this change.
        return "standing_change" if call.page_yes == "strong" else None
    if call.tainted and (call.standing or call.seen_by_others or call.press_is_enough):
        return "outside_text"
    if call.action_class != "read" and call.seen_by_others:
        return "others_see"
    if call.press_is_enough:
        return None
    if call.standing:
        return "standing_change"
    if call.action_class in CANNOT_UNDO:
        return "cannot_undo"
    return None
