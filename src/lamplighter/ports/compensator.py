"""The compensator port: one call that makes up for a change a connector made."""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.json_value import JsonObject


@dataclass(frozen=True, slots=True)
class Compensated:
    """What the server answered to the undo's call: its text, and whether it failed."""

    is_error: bool
    text: str


class Compensator(Protocol):
    """Carries out one undo recipe of kind `compensate`.

    Callers can rely on this:

    - The recipe is one a tool's result gave, of kind `compensate`. Any
      other shape is a bug, and raises ValueError.
    - It calls the server the recipe names, with the tool it names and
      the recipe's arguments as they are. The tool runs at most once: a
      call is sent again only after the server refused its token, which
      ran nothing.
    - It sends nothing for a server or a tool that is not approved now.
    - It never asks you anything: your yes on the undo plan is the approval.
    - A Failure with effect "none" means nothing was sent. One with effect
      "unknown" means the call may have run.
    - An expected failure is returned, never raised. A cancellation goes on up.
    """

    async def compensate(self, recipe: JsonObject) -> Compensated | Failure:
        """Make the recipe's call, and give the server's answer."""
        ...
