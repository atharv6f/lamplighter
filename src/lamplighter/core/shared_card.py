"""One question for several changes of one reply, so one yes covers them all.

The question shows every change whole, and the yes is bound to all of them in
their order. Each call also keeps the hash of its own action, so when it runs
it must still be the call you were shown.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.action import card_hash
from lamplighter.core.changed_call import may_change
from lamplighter.core.deletes import deletes_for_good
from lamplighter.core.kind_of_yes import strictest
from lamplighter.core.policy import (
    CARRIED_OVER,
    PRIVATE_DETAIL,
    REPEATED_CHANGE,
    STANDING_RULES,
    Decision,
)
from lamplighter.core.question import MOST_SUMMARY_CHARS, several_text, summary_of
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import OpenCall
from lamplighter.core.shared_words import Leaving
from lamplighter.ports import Action, CodeReason, JsonObject, JsonValue, ToolEntry

# More than this is not read before a yes.
MOST_CHANGES = 10
# What these rules ask about has a reason of its own to be read, so it is
# asked alone.
_ASKED_ALONE = (*STANDING_RULES, PRIVATE_DETAIL, CARRIED_OVER, REPEATED_CHANGE)


@dataclass(frozen=True, slots=True)
class NextCall:
    """A call after the one being decided, in the same reply.

    `slip` is the refusal of a call that names a day that looks wrong, or an
    address nobody gave. `leaving` is what it would send or carry over.
    """

    call: OpenCall
    entry: ToolEntry
    slip: Decision | None
    leaving: Leaving


@dataclass(frozen=True, slots=True)
class Change:
    """One change a question is put for, with the yes it would take alone."""

    call: OpenCall
    action: Action
    entry: ToolEntry
    decision: Decision
    code_reason: CodeReason | None

    @property
    def deletes(self) -> bool:
        """Say whether it deletes for good."""
        return deletes_for_good(self.action, self.decision.rule_id)

    @property
    def summary(self) -> str:
        """Give what you are shown of it."""
        action = self.action
        return summary_of(
            action.tool,
            action.action_class,
            action.outward,
            action.args,
            self.decision,
            self.call.pick,
        )


def may_share(entry: ToolEntry, decision: Decision) -> bool:
    """Say whether a call the policy asks about may be asked about with others."""
    return (
        decision.decision == "ask"
        and decision.rule_id not in _ASKED_ALONE
        and entry.action_class != "read"
        # How much of a yes a change on an own page takes is known only from its plan.
        and not (entry.standing or entry.own_pages)
        and not (entry.checked_first or entry.saves_first)
        # Its file is made only in its own turn.
        and entry.sheet_into is None
    )


def that_fit(changes: Sequence[Change]) -> tuple[Change, ...]:
    """Give the changes, from the first, that one question can show whole."""
    fit = tuple(changes[:MOST_CHANGES])
    while len(fit) > 1 and len(card_summary(fit)) > MOST_SUMMARY_CHARS:
        fit = fit[:-1]
    return fit


def card_summary(changes: Sequence[Change]) -> str:
    """Give the one text that shows every change."""
    return several_text([change.summary for change in changes])


def shared_fields(
    changes: Sequence[Change], places: Sequence[JsonObject], spec: RunSpec
) -> JsonObject:
    """Give what the question of several changes saves beside the first one's fields.

    `places` says of each change where it goes, or is empty for it.
    """
    also: list[JsonValue] = [
        {**_also(change, spec), **place}
        for change, place in zip(changes[1:], places[1:], strict=True)
    ]
    return {
        **places[0],
        "summary": card_summary(changes),
        "code_reason": strictest([change.code_reason for change in changes]),
        "deletes": all(change.deletes for change in changes),
        # One touch covers them all, so the gravest says what it takes.
        "sensitive": any(change.deletes for change in changes),
        "card_hash": card_hash([change.action.action_hash for change in changes]),
        "may_change": may_change(changes[0].call.pick, changes[0].entry, spec),
        "also": also,
    }


def _also(change: Change, spec: RunSpec) -> JsonObject:
    action = change.action
    return {
        "call_index": change.call.place,
        "call_id": change.call.call.id,
        "action_hash": action.action_hash,
        "action_class": action.action_class,
        "outward": action.outward,
        "seen_by_others": action.seen_by_others,
        "target": action.target,
        "rule_id": change.decision.rule_id,
        "reason": change.decision.reason,
        # Also when it is None, since the first one's stands beside it.
        "may_change": may_change(change.call.pick, change.entry, spec),
    }
