"""The port that finds the names of people in a text."""

from collections.abc import Sequence
from typing import Protocol

from lamplighter.ports.failure import Failure


class NameFinder(Protocol):
    """Finds the people named in passages of text, on this machine alone.

    Callers can rely on this:

    - Nothing of a passage leaves this machine, and nothing of it is kept.
    - Each name comes back in the words of the passage it stands in, in the
      order of the passages. A name that two passages hold may come twice.
    - The answer is a guess. A name may be missing, a product or a place may
      be taken for a person, and a first name may come alone. Finding no one
      is an answer with no names, not a failure.
    - A call ends by itself within ten seconds.
    - An expected failure is returned, never raised, with the `effect`
      "none". Its message holds no word of a passage.
    """

    async def people_in(self, passages: Sequence[str]) -> tuple[str, ...] | Failure:
        """Give the names of the people in `passages`, each read on its own."""
        ...
