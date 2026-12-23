"""The port that tells the names of people from other words."""

from collections.abc import Sequence
from typing import Protocol

from lamplighter.ports.failure import Failure


class NameFinder(Protocol):
    """Finds the people named in short runs of words, on this machine alone.

    Callers can rely on this:

    - Nothing of a run leaves this machine, and nothing of it is kept.
    - A name comes back as its run writes it, in the order of the runs. It
      may be a part of the run, or a first name alone.
    - The answer is a guess. A person may be missed, and a product or a
      place may be taken for one. Finding no one is an answer with no
      names, not a failure.
    - A call ends by itself within ten seconds.
    - An expected failure is returned, never raised, with the `effect`
      "none". Its message holds no word of a run.
    """

    async def people_in(self, runs: Sequence[str]) -> tuple[str, ...] | Failure:
        """Give the names of the people in `runs`, such as "Grant Hollis"."""
        ...
