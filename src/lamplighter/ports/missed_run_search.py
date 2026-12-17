"""The port that finds the times a job was due and did not run, by its name."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure


@dataclass(frozen=True, slots=True)
class FoundMissed:
    """A time a job was due and did not run: its row was skipped or refused.

    `key` is the occurrence's key, `reason` why it did not run as the
    ledger saved it, and `private` whether the job was private then.
    """

    key: str
    job_id: str
    due_at: str
    reason: str | None
    private: bool


class MissedRunSearch(Protocol):
    """Finds words in the names of the jobs whose times did not run. It saves nothing.

    Callers can rely on this:
    - `words` are already folded to one case, as `str.casefold` folds them,
      and none is empty. A job's name holds a word when its folded form
      holds it. A job's name is its id.
    - A hit is an occurrence the ledger ended `skipped` or `refused`, of a
      job whose name holds every word.
    - The list is newest due time first, and holds at most `limit` hits.
    - An expected failure is returned, never raised.
    """

    async def missed(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundMissed, ...] | Failure:
        """Give the times a job did not run whose job's name holds every word."""
        ...
