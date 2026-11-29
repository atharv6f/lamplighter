"""The port that runs a check that is a file, and gives its verdict."""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.job_result import JobResult
from lamplighter.ports.verdict import CheckVerdict

# The largest script a check may be, in bytes.
MOST_SCRIPT_BYTES = 65_536


@dataclass(frozen=True, slots=True)
class CheckRef:
    """Which check to run, and the SHA-256 its file's bytes must have."""

    name: str
    hash: str


class Check(Protocol):
    """Runs a check that is a file, and gives its verdict.

    Callers can rely on this:

    - `run` never raises, but for the cancellation of its task, which it
      lets through once the command it started has ended. A crash, a time
      limit, a missing file or a file whose hash is not `ref.hash` gives
      `unknown`, with the reason as evidence. No `Failure` crosses it.
      The one exception is a ref whose name is not a check's name or whose
      hash is not a SHA-256: no verdict can name it, so it is a bug of the
      caller and raises ValueError.
    - The check reads the work folder, changes nothing in it, and reaches
      no network. It never runs a file other than the one whose bytes hash
      to `ref.hash`.
    - The verdict's `check_id` is `ref.name`, its `check_hash` is
      `ref.hash`, and it passes `verdict_problems`.
    - The same result and the same folder give the same verdict, for a
      check that reads only the folder and what it is given.
    """

    async def run(self, ref: CheckRef, result: JobResult) -> CheckVerdict:
        """Run the check named by `ref` on `result`, and give its verdict."""
        ...
