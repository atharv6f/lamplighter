"""A check for the seeded runs: its verdicts are drawn from the seed, not from a script.

A verdict is a function of the seed, the run's occurrence and its attempt,
so a run asked again after a kill gets the same verdict, and a repair, the
next attempt, may get another. Everything the check port promises about a
ref, a missing check or a changed one is the fake check's, which this
check hands each call to with the verdict it drew.
"""

import hashlib
from collections.abc import Callable, Mapping

from lamplighter.adapters import FakeCheck, HeldCheck
from lamplighter.ports import (
    CheckOutcome,
    CheckRef,
    CheckVerdict,
    JobResult,
    WakeAnswer,
    WakeResult,
)

# Three in five pass. A fail starts a repair; an unknown is an answer of
# its own and starts none.
OUTCOMES: tuple[CheckOutcome, ...] = ("pass", "pass", "pass", "fail", "unknown")
WAKES: tuple[WakeResult, ...] = ("wake", "nothing_new", "unclear")


class SeededCheck:
    """Draws each verdict and each wake from a hash. Satisfies Check.

    `hashes` gives the hash of each check the store's checks folder holds,
    by name. `occurrence_of` names the occurrence a result is a run of.
    A drawn verdict keeps the fake's labels for a check that read the
    reply, `tainted` and its evidence line, though the draw never reads it.
    """

    def __init__(
        self,
        seed: int,
        hashes: Mapping[str, str],
        occurrence_of: Callable[[JobResult], str],
    ) -> None:
        """Draw from `seed`, for the checks of `hashes`."""
        self._seed = seed
        self._hashes = dict(hashes)
        self._occurrence_of = occurrence_of

    async def run(self, ref: CheckRef, result: JobResult) -> CheckVerdict:
        """Give the verdict drawn for this run's occurrence and attempt."""
        key = f"{self._occurrence_of(result)}/{result.attempt}"
        outcome = OUTCOMES[_drawn(self._seed, "run", key, len(OUTCOMES))]
        return await self._fake({result.reply: outcome}, {}).run(ref, result)

    async def wake(self, ref: CheckRef, job_id: str, due_at: str) -> WakeAnswer:
        """Give the wake drawn for the job's occurrence due at `due_at`."""
        result = WAKES[_drawn(self._seed, "wake", f"{job_id}@{due_at}", len(WAKES))]
        return await self._fake({}, {due_at: result}).wake(ref, job_id, due_at)

    def _fake(
        self, outcomes: Mapping[str, CheckOutcome], wakes: Mapping[str, WakeResult]
    ) -> FakeCheck:
        # A fake check that holds every check of the folder, each answering
        # this one call as drawn.
        held = {
            name: HeldCheck(digest, outcomes, wakes)
            for name, digest in self._hashes.items()
        }
        return FakeCheck(held)


def _drawn(seed: int, what: str, key: str, choices: int) -> int:
    # A hash, not Python's `hash`, which changes with PYTHONHASHSEED.
    digest = hashlib.sha256(f"{seed}/{what}/{key}".encode()).digest()
    return int.from_bytes(digest[:8]) % choices
