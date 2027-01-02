"""The port that reads which changes were made in your accounts, and in what order."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.json_value import JsonObject


@dataclass(frozen=True, slots=True)
class MadeChange:
    """One change made in an account: the tool's full name, and its arguments."""

    tool: str
    arguments: JsonObject


class ChangesMade(Protocol):
    """Reads the changes made in accounts, from every chat and job.

    Callers can rely on this:
    - `newest` gives the changes made with a tool of one of `accounts`, newest
      first, and no more than `limit`.
    - Only a change that is known to have been made is given. One put back
      since is left out.
    - With `kept_here` False, no change of a session that is kept here, or that ever
      had a kept run, is given.
    - An expected failure is returned, never raised.
    """

    async def newest(
        self, accounts: Sequence[str], kept_here: bool, limit: int
    ) -> tuple[MadeChange, ...] | Failure:
        """Give the newest changes made in these accounts."""
        ...
