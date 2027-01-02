"""Builds the question put to you for one call, and the notices when one closes.

Every text here is made by harness code from the saved call, never from
the model's words. A value is escaped so that what is shown is printable
ASCII on one line: nothing in it can move the cursor, hide text, reorder
it, or pass one letter for another.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from lamplighter.core.account_picks import SavedPick
from lamplighter.core.harness_texts import ASKED_BY_SUB_RUN
from lamplighter.core.pick_account import PickRule
from lamplighter.core.policy import (
    ACCOUNT_ANSWER,
    ALWAYS_ASKS,
    CARRIED_OVER,
    COMPANY_ACCOUNT,
    HANDED_CALL,
    HELD_SEND,
    NO_RULE,
    OTHERS_SKILL,
    OWN_PAGE,
    PRIVATE_DETAIL,
    PUT_ASIDE,
    READER_CHANGE,
    REPEATED_CHANGE,
    RUN_FELL_SHORT,
    SERVER_ASKS,
    STANDING_CHANGE,
    TAINTED_OUTWARD,
    TAINTED_STANDING,
    Decision,
    not_plain_reason,
)
from lamplighter.ports import (
    Action,
    ActionClass,
    JsonObject,
    JsonValue,
    ServerQuestion,
    saved_json,
)

# The most characters the whole summary may take. Nobody can check a
# longer question, and a yes to it would be a guess. It also keeps every
# question one Telegram message with its buttons: the values are escaped
# to ASCII and the tool's name and the rule's id are ASCII, so each
# character is one of Telegram's 4,096 UTF-16 units, and the lines around
# the summary stay well within the rest.
MOST_SUMMARY_CHARS = 3_500
# A long value keeps at least so many of its characters, and the note after it
# says how many are missing.
_LEAST_KEPT = 200
_NOTE_ROOM = len(" [1000000 more characters. The app on your Mac shows them]")
# How a question, and a review of a connector, name each class.
CLASS_WORDS: dict[ActionClass, str] = {
    "read": "a read",
    "reversible_write": "a change that can be undone",
    "compensable": "a change that can be made up for",
    "irreversible": "a change that cannot be undone",
    "external_message": "a message to someone",
}
# Why a call goes to its account, said after the account's name.
_PICKED_FOR: dict[PickRule, str] = {
    "named": "since you named it",
    "there": "since that is where the thing is",
    "chat": "since this chat last used it",
    "people": "since you last wrote to them from it",
    "main": "since it is your main one",
}
_OUTWARD_READ = "a read that sends something off this Mac"
_NAMED = {"\\": "\\\\", "\n": "\\n", "\t": "\\t", "\r": "\\r"}
# How long the reasons of a held text may be in its question. The call was put aside
# only if its question had this much room left.
_MOST_WHY = 290
# Why a rule of the policy's own asks, where the rule alone says it.
_FIXED_WHYS = {
    TAINTED_OUTWARD: "This session has read text from outside.",
    OTHERS_SKILL: "This session uses a skill someone else wrote.",
    TAINTED_STANDING: (
        "This session has read text from outside, and this sets up or changes"
        " a job, a skill or a folder of this Mac."
    ),
    STANDING_CHANGE: (
        "A job, skill or open folder outlasts this session, so it always asks."
    ),
    READER_CHANGE: "A reader asks before each step that can act as you.",
    HANDED_CALL: "You are asked before anything leaves this Mac.",
    PUT_ASIDE: "It needed your yes when the job's run came to it.",
    REPEATED_CHANGE: "An earlier try of this job already did this.",
    ACCOUNT_ANSWER: "You said to ask first in this account.",
    ALWAYS_ASKS: "Others see this change, or nothing can put it back.",
    COMPANY_ACCOUNT: "An organization runs this account, so every change in it asks.",
    NO_RULE: "No rule allows it.",
}


def escaped(text: str) -> str:
    """Give the text as printable ASCII, every other character written as an escape.

    A space that follows another space is escaped too, so padding shows.
    """
    shown: list[str] = []
    before = ""
    for char in text:
        shown.append(_escaped_char(char, before))
        before = char
    return "".join(shown)


def value_text(value: JsonValue) -> str:
    """Give an argument's value as shown: a text as it is, anything else as saved JSON.

    The saved JSON is the form the action's hash is made from, so what you
    read is what the yes is bound to.
    """
    return escaped(value if isinstance(value, str) else saved_json(value))


@dataclass(frozen=True, slots=True)
class Summary:
    """The summary of a call, and whether it shows every argument whole."""

    text: str
    whole: bool


def summary_within(
    most: int, action: Action, decision: Decision, pick: SavedPick | None
) -> Summary:
    """Give a call's summary in at most `most` characters, its longest values cut.

    A cut value says how much is missing, and the app shows it whole beside the
    summary. One that is too long all the same, for what else it has, stays so.
    """
    head = _head(action.tool, action.action_class, action.outward, decision, pick)
    values = {name: value_text(value) for name, value in action.args.items()}
    text = _with_values(head, values)
    if len(text) <= most:
        return Summary(text, whole=True)
    return Summary(_with_values(head, _cut(values, len(text) - most)), whole=False)


def _cut(values: Mapping[str, str], over: int) -> dict[str, str]:
    # The longest value first, so that a short one, such as an address, stays whole.
    cut = dict(values)
    for name in sorted(values, key=lambda each: len(values[each]), reverse=True):
        shown = values[name]
        kept = max(len(shown) - over - _NOTE_ROOM, _LEAST_KEPT)
        missing = len(shown) - kept
        if over <= 0 or missing <= _NOTE_ROOM:
            break
        note = f" [{missing} more characters. The app on your Mac shows them]"
        cut[name] = f"{shown[:kept]}{note}"
        over -= missing - len(note)
    return cut


def _with_values(head: str, values: Mapping[str, str]) -> str:
    lines = [f"  {escaped(name)}: {values[name]}" for name in sorted(values)]
    return "\n".join((head, *lines))


def summary_of(
    tool: str,
    action_class: ActionClass,
    outward: bool,
    arguments: JsonObject,
    decision: Decision,
    pick: SavedPick | None,
) -> str:
    """Give the summary of a call that asks: what it is, why, and every argument.

    `pick` is the account it goes to, or None for a call of no account. It is
    said when there was another to choose.
    """
    values = {name: value_text(value) for name, value in arguments.items()}
    return _with_values(_head(tool, action_class, outward, decision, pick), values)


def _head(
    tool: str,
    action_class: ActionClass,
    outward: bool,
    decision: Decision,
    pick: SavedPick | None,
) -> str:
    words = _OUTWARD_READ if action_class == "read" and outward else None
    first = f"{tool} asks for your yes: {words or CLASS_WORDS[action_class]}."
    head = f"{first} {_why(decision)}"
    if pick is None or not pick.several:
        return head
    return f"{head}\n{_account_line(pick)}"


def several_text(summaries: Sequence[str]) -> str:
    """Give the summary of one question for several calls, each with its own."""
    first = f"{len(summaries)} changes, and one yes runs them all."
    numbered = (f"{place}. {text}" for place, text in enumerate(summaries, 1))
    return "\n".join((first, *numbered))


def _account_line(pick: SavedPick) -> str:
    whose = "" if pick.address is None else f" ({escaped(pick.address)})"
    why = _PICKED_FOR.get(pick.rule)
    reason = "" if why is None else f", {why}"
    return f"In {escaped(pick.app)}: {escaped(pick.name)}{whose}{reason}."


def server_asks_decision(policy: Decision) -> Decision:
    """Give the decision of a call whose server asked you, from the policy's own.

    The policy allowed the call or asked about it. Its reason is kept in
    the question, so you see why your rules would have run it or asked.
    """
    if policy.decision == "allow":
        why = f"Your rules allow it ({policy.rule_id}), and its server asks you too."
    else:
        why = f"{_why(policy)} Its server asks you too."
    return Decision("ask", SERVER_ASKS, why)


def server_lines(question: ServerQuestion) -> str:
    """Give the server's question as shown under the call: its words, and your yes.

    The words are shown whole, since your yes is bound to all of them.
    """
    return (
        f"{escaped(question.server)} asks: {escaped(question.text)}\n"
        f"Your yes sends {escaped(question.yes)} (the server calls it"
        f' "{escaped(question.label)}").'
    )


def minute_text(at: str) -> str:
    """Give a time in the log's format as its date and minute, the seconds dropped."""
    return f"{at[:10]} {at[11:16]}"


def question_text(summary: str, expires_at: str) -> str:
    """Give the question as you see it: the summary, how to answer, when it closes."""
    return (
        f"{summary}\nType yes to run it once, or no. Anything else you type sets it"
        f" aside. It closes at {minute_text(expires_at)} UTC."
    )


def child_question_text(kind: str, summary: str, expires_at: str) -> str:
    """Give the question a sub-run's child asks you: whose it is, the summary,
    how to answer, when it closes.

    Only a yes or a no reaches the child. Anything else goes to your
    session, which waits for the child, so nothing sets the question aside.
    """
    asked_by = ASKED_BY_SUB_RUN.format(kind=kind)
    return (
        f"{asked_by}\n{summary}\nType yes to run it once, or no. It closes at"
        f" {minute_text(expires_at)} UTC."
    )


def closed_text(tool: str, expires_at: str) -> str:
    """Give the notice of a question that closed with no answer."""
    return (
        f"The question for {tool} closed at {minute_text(expires_at)} UTC with no"
        " answer. Nothing ran."
    )


def set_aside_text(tool: str) -> str:
    """Give the notice of a question your message set aside."""
    return f"Your message set the question for {tool} aside. Nothing ran."


def stays_open_text(expires_at: str) -> str:
    """Give the line shown when the input ends with a question still open."""
    return (
        f"[The question stays open until {minute_text(expires_at)} UTC. Carry on"
        " this session to answer it.]"
    )


def _why(decision: Decision) -> str:
    said = _FIXED_WHYS.get(decision.rule_id)
    if said is not None:
        return said
    if decision.rule_id in (PRIVATE_DETAIL, CARRIED_OVER):
        return escaped(f"I{decision.reason[1:]}.")
    if decision.rule_id == SERVER_ASKS:
        return decision.reason
    if decision.rule_id == OWN_PAGE:
        return f"{decision.reason[0].upper()}{decision.reason[1:]}."
    if decision.rule_id == RUN_FELL_SHORT:
        return f"This job may send there by itself, but {decision.reason}."
    if decision.rule_id == HELD_SEND:
        # Never so long that a question which fits becomes one that doesn't.
        said = (
            "This job may send there by itself, but the text was held when it was"
            f" read first: {decision.reason}."
        )
        shown = escaped(said)
        return shown if len(shown) <= _MOST_WHY else f"{shown[: _MOST_WHY - 3]}..."
    if decision.reason == not_plain_reason(decision.rule_id):
        return (
            "The line cannot be read for sure, and the rule"
            f" {decision.rule_id} may match it."
        )
    return f"The rule {decision.rule_id} asks for it."


def _escaped_char(char: str, before: str) -> str:
    if char in _NAMED:
        return _NAMED[char]
    if char == " ":
        return "\\x20" if before == " " else " "
    point = ord(char)
    if 0x20 < point < 0x7F:
        return char
    if point <= 0xFF:
        return f"\\x{point:02x}"
    if point <= 0xFFFF:
        return f"\\u{point:04x}"
    return f"\\U{point:08x}"
