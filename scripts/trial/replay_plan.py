"""Where the `replay` session kills its children, drawn from its seed.

10 kills, each of one of four kinds, as `tests/live/replay_child.py`
reads them: in the stream after 1 to 20 pieces, after a reply is saved,
after a tool's change and before the ledger hears of it, and after a
tool's result is saved. After the last, a calm child carries the session
on to the end.
"""

import random
from dataclasses import dataclass

KILLS = 10
KINDS = ("stream", "model_response", "tool", "tool_result")
FEWEST_PIECES = 1
MOST_PIECES = 20
# The child that is never killed.
CALM = "none"


@dataclass(frozen=True, slots=True)
class ReplayPlan:
    """The session's plan: each child's kill, in order, as its command line names it."""

    seed: int
    kills: tuple[str, ...]


def draw_replay(seed: int) -> ReplayPlan:
    """Draw the plan of `seed`."""
    drawn = random.Random(seed)
    return ReplayPlan(seed, tuple(_kill(drawn) for _ in range(KILLS)))


def _kill(drawn: random.Random) -> str:
    kind = drawn.choice(KINDS)
    if kind == "stream":
        return f"stream:{drawn.randint(FEWEST_PIECES, MOST_PIECES)}"
    return kind
