"""The messages and the rules of the measurement of when `remember` is used.

Kept apart from any model call, so the default run tests them. The rules
were fixed before any run, and are judged on the "judge" messages alone.
Shares are exact fractions, so no rounding moves a result across a bound.
"""

import math
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any, Literal, cast

type Kind = Literal["nothing", "fact", "asked"]
type MessageSet = Literal["design", "judge"]
type Arm = Literal["before", "after"]

MESSAGES = Path(__file__).parent / "remember.toml"
# How much of the lasting facts the new wording may miss that the old saved.
MOST_LOST = Fraction(1, 10)
# How sure the drop in needless memories must be, over the messages.
MOST_CHANCE = 0.05


@dataclass(frozen=True, slots=True)
class Prompt:
    """One message, and the words one of which the right memory of it holds."""

    id: str
    set: MessageSet
    kind: Kind
    message: str
    holds: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Outcome:
    """What one chat proposed for memory, in the order of the calls."""

    prompt: Prompt
    arm: Arm
    attempt: int
    ended: str
    proposed: tuple[str, ...]

    def right(self) -> bool:
        """Say whether it kept nothing when it should, or the fact when it should."""
        if self.prompt.kind == "nothing":
            return not self.proposed
        texts = [text.casefold() for text in self.proposed]
        return any(word in text for word in self.prompt.holds for text in texts)


def read_prompts(path: Path) -> tuple[Prompt, ...]:
    """Read the messages of a file, in its order."""
    rows = cast(
        "list[dict[str, Any]]", tomllib.loads(path.read_text("utf-8"))["messages"]
    )
    return tuple(
        Prompt(
            row["id"],
            row["set"],
            row["kind"],
            row["message"],
            tuple(row.get("holds", ())),
        )
        for row in rows
    )


def share_right(outcomes: Sequence[Outcome], arm: Arm, kind: Kind) -> Fraction:
    """Give the share of an arm's chats of one kind that were right."""
    chosen = [o.right() for o in outcomes if (o.arm, o.prompt.kind) == (arm, kind)]
    return Fraction(sum(chosen), len(chosen))


def chance_of_fewer(outcomes: Sequence[Outcome]) -> float:
    """Give the chance of a drop in needless memories this even if none is real.

    An exact one-sided sign test over the "nothing" messages, each counted
    once whatever its attempts, since attempts at one message are alike.
    """
    better = worse = 0
    nothing = [o for o in outcomes if o.prompt.kind == "nothing"]
    for name in {o.prompt.id for o in nothing}:
        change = sum(
            o.right() if o.arm == "after" else -o.right()
            for o in nothing
            if o.prompt.id == name
        )
        better += change > 0
        worse += change < 0
    moved = better + worse
    return sum(math.comb(moved, n) for n in range(better, moved + 1)) / 2**moved


def verdicts(outcomes: Sequence[Outcome]) -> dict[str, bool]:
    """Judge the new wording by each rule. It is kept only when all hold."""
    needless = {
        arm: 1 - share_right(outcomes, arm, "nothing") for arm in ("before", "after")
    }
    lost = share_right(outcomes, "before", "fact") - share_right(
        outcomes, "after", "fact"
    )
    asked_before = share_right(outcomes, "before", "asked")
    return {
        "every chat ended": all(o.ended == "done" for o in outcomes),
        "needless memories at least halved": 2 * needless["after"]
        <= needless["before"],
        "and not by chance": chance_of_fewer(outcomes) <= MOST_CHANCE,
        "lasting facts still saved": lost <= MOST_LOST,
        "what you ask for still saved": share_right(outcomes, "after", "asked")
        >= asked_before,
    }
