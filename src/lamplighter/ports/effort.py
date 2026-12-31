"""How hard a model can be told to think, from none at all to the most."""

from collections.abc import Collection
from dataclasses import dataclass
from typing import Literal

type Effort = Literal["none", "minimal", "low", "medium", "high", "xhigh", "max"]
# From the least to the most. A model has only some of these, and its maker says
# which. `none` is no thinking at all.
EFFORTS: tuple[Effort, ...] = (
    "none",
    "minimal",
    "low",
    "medium",
    "high",
    "xhigh",
    "max",
)


def as_effort(value: object) -> Effort | None:
    """Give the value as an effort, or None when it is none of them."""
    return next((effort for effort in EFFORTS if effort == value), None)


def in_order(efforts: Collection[Effort]) -> tuple[Effort, ...]:
    """Give these efforts from the least to the most."""
    return tuple(effort for effort in EFFORTS if effort in efforts)


@dataclass(frozen=True)
class EffortRange:
    """How hard one model can be told to think.

    `efforts` go from the least to the most, and are empty when the model has no
    such choice or nothing says which it has. `usual` is the one it uses when it
    is told nothing, or None when nobody says which that is.
    """

    efforts: tuple[Effort, ...] = ()
    usual: Effort | None = None
