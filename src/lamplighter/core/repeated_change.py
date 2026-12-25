"""Which changes a repair would make a second time, read from its session's log. Pure.

A repair starts fresh, and a model that is told what was already made may
still make it again, such as a second mail draft. So the policy stops such a
change once, and leaves the next to you. A change is known by its target: a
connector's names its tool and, where one call is about one thing, that thing.
So a second draft is a repeat, and a star on another mail is not.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.earlier_changes import earlier_changes
from lamplighter.core.event_types import TOOL_INTENT, TOOL_RESULT
from lamplighter.core.policy import REPEATED_CHANGE, Repeat
from lamplighter.ports import Event


@dataclass(frozen=True, slots=True)
class Repeats:
    """The targets the earlier attempts changed, and what came of changing them again.

    `refused` holds the target and the seq of each call this run was refused
    for it, and `allowed` the targets you said yes to. A yes covers the rest
    of the run, so a job that makes ten pages asks once.
    """

    changed: frozenset[str] = frozenset()
    refused: tuple[tuple[str, int], ...] = ()
    allowed: frozenset[str] = frozenset()

    def of(self, target: str, reply_seq: int) -> Repeat:
        """Say whether a change of `target` in the reply at `reply_seq` is a repeat.

        A refusal of the same reply does not count as told: the model had
        not read it when it wrote the call.
        """
        if target not in self.changed or target in self.allowed:
            return "no"
        told = any(name == target and seq < reply_seq for name, seq in self.refused)
        return "told" if told else "untold"


def repeats_of(earlier: Sequence[Event], run: Sequence[Event]) -> Repeats:
    """Give the repeats of a repair: `earlier` are the attempts' events, `run` its own.

    Both are oldest first.
    """
    ruled = [
        (each.type, str(each.payload["target"]), each.seq)
        for each in run
        if each.payload.get("rule_id") == REPEATED_CHANGE and "target" in each.payload
    ]
    return Repeats(
        frozenset(
            change.target
            for change in earlier_changes(earlier)
            if change.target is not None
        ),
        tuple((target, seq) for kind, target, seq in ruled if kind == TOOL_RESULT),
        # A call this rule asked about is started only on your yes.
        frozenset(target for kind, target, _ in ruled if kind == TOOL_INTENT),
    )
