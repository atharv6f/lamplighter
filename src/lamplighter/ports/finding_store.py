"""The port that keeps what the looks of your checks found, until you were told."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure

# `trouble` says that a check couldn't look, in words written by code.
type FindingKind = Literal["found", "trouble"]


@dataclass(frozen=True, slots=True)
class FindingQuestion:
    """What only you know about a finding, with its ready answers."""

    text: str
    answers: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Finding:
    """One thing a look found, in the model's words, and what it is marked with.

    `id` is made from the look's due time and its place in what the look said, so
    the same finding saved again is the same one. `session_id` is the look's.
    `topic` holds the words of the topic it is about, None when the check has none
    or this is trouble. `user_must` and `otherwise` are what only you can do and
    what goes wrong if you don't, both empty for news. `by` is the instant by which
    you must have acted. `outside` says that the look read text from outside, and
    `kept_here` that its words stay on this Mac.
    """

    id: str
    job_id: str
    session_id: str
    headline: str
    words: str
    found_at: str
    kind: FindingKind = "found"
    topic: str | None = None
    user_must: str = ""
    otherwise: str = ""
    by: str | None = None
    question: FindingQuestion | None = None
    outside: bool = False
    kept_here: bool = False


@dataclass(frozen=True, slots=True)
class SavedFinding:
    """A finding, and how far it came on its way to you.

    `due_at` is when its time to tell came, and None while it waits for that.
    `counted` says whether it took one of the day's places of a check that reads
    what anyone sends. `told_at` is when it stood in its chat. One that was
    dropped is never told.
    """

    finding: Finding
    due_at: str | None = None
    counted: bool = False
    told_at: str | None = None
    dropped_at: str | None = None


class FindingStore(Protocol):
    """Every finding of every check there is.

    Callers can rely on this:
    - `save` keeps each new finding, all of them or none. One whose id is saved
      already changes nothing, and neither does one of a job that is not there:
      it was deleted while its look ran.
    - `waiting` gives every finding neither told nor dropped, in the order found,
      then by id. One of a deleted check is not among them until that is back.
    - `of_job` gives a check's findings, the newest found first, at most `limit`.
    - `make_due`, `mark_told` and `drop` change only findings that wait, and only
      a due one is told. A second call changes nothing. An id that is not there
      changes nothing.
    - A finding goes with its check: it is kept, brought back and emptied with it.
    - Each call that writes is one transaction, forced to the drive before it
      returns.
    - An expected failure is returned, never raised.
    """

    async def save(self, findings: Sequence[Finding]) -> None | Failure:
        """Keep what a look found."""
        ...

    async def waiting(self) -> tuple[SavedFinding, ...] | Failure:
        """Give every finding you were not told yet, the oldest first."""
        ...

    async def of_job(
        self, job_id: str, limit: int
    ) -> tuple[SavedFinding, ...] | Failure:
        """Give a check's newest findings, the newest first."""
        ...

    async def make_due(
        self, ids: Collection[str], at: str, counted: bool
    ) -> None | Failure:
        """Note that the time to tell these came at `at`."""
        ...

    async def mark_told(self, ids: Collection[str], at: str) -> None | Failure:
        """Note that these stand in their chat."""
        ...

    async def drop(self, ids: Collection[str], at: str) -> None | Failure:
        """Note that these are never told, as nothing asks for them now."""
        ...
