"""The port that runs a check that is a file, and gives its verdict."""

from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.job_result import JobResult
from lamplighter.ports.verdict import CheckVerdict

# The largest script a check may be, in bytes.
MOST_SCRIPT_BYTES = 65_536
# The first line of a check in Python. A script with any other is in bash.
PYTHON_LINE = "#!/usr/bin/env python3"
# The lines a script says about itself with, each in its first five.
VERIFIES_LINE = "# strength: verifies"
READS_REPLY_LINE = "# reads: reply"
# The longest a wake test's evidence may be. It goes to the log only.
MOST_WAKE_EVIDENCE_CHARS = 300

# What a wake test found: something new, so the run starts; nothing new,
# so it is skipped; or no answer, so it starts, as a job with no test does.
type WakeResult = Literal["wake", "nothing_new", "unclear"]


@dataclass(frozen=True, slots=True)
class CheckRef:
    """Which check to run, and the SHA-256 its file's bytes must have."""

    name: str
    hash: str


@dataclass(frozen=True, slots=True)
class WakeAnswer:
    """What a wake test found, and one line of why, for the log only."""

    result: WakeResult
    evidence: str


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
    - The check is given what the run changed and what it read apart, so
      a call that only reads is never among its changes.
    - The verdict's `check_id` is `ref.name`, its `check_hash` is
      `ref.hash`, and it passes `verdict_problems`.
    - The same result and the same folder give the same verdict, for a
      check that reads only the folder and what it is given.
    - `wake` runs a wake test the same way, behind the same wall, and
      never raises but as `run` does. It answers `nothing_new` only when
      the script ran and exited 1, and `wake` only when it exited 0. A
      crash, a time limit, a missing file or a file whose hash is not
      `ref.hash` gives `unclear`. Its evidence is one line of at most 300
      characters.
    """

    async def run(self, ref: CheckRef, result: JobResult) -> CheckVerdict:
        """Run the check named by `ref` on `result`, and give its verdict."""
        ...

    async def wake(self, ref: CheckRef, job_id: str, due_at: str) -> WakeAnswer:
        """Run the wake test named by `ref` for the occurrence due at `due_at`."""
        ...
