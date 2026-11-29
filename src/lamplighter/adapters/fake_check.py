"""A check that runs nothing and answers each reply from a table."""

from collections.abc import Mapping
from dataclasses import dataclass

from lamplighter.ports import (
    CheckOutcome,
    CheckRef,
    CheckVerdict,
    Evidence,
    JobResult,
    is_check_name,
    is_hash,
    verdict_problems,
)


@dataclass(frozen=True, slots=True)
class HeldCheck:
    """A check the fake holds: the hash of its bytes, and its outcome for each reply."""

    hash: str
    outcomes: Mapping[str, CheckOutcome]


class FakeCheck:
    """Answers each check from a table, as the script check would. Satisfies Check.

    A name it does not hold, or a ref whose hash is not the one it holds,
    gives `unknown` with the script check's own note. A reply the table has
    no outcome for gives `unknown`, as a script that printed nothing does.
    It notes every call in `calls`, so a test can see that a check ran once.
    """

    def __init__(self, checks: Mapping[str, HeldCheck]) -> None:
        """Hold the checks of `checks`, by name."""
        self._checks = dict(checks)
        self.calls: list[tuple[CheckRef, JobResult]] = []

    async def run(self, ref: CheckRef, result: JobResult) -> CheckVerdict:
        """Note the call, then give the table's verdict for the reply."""
        self.calls.append((ref, result))
        if not is_check_name(ref.name) or not is_hash(ref.hash):
            raise ValueError(f"a check ref names no check: {ref}")
        held = self._checks.get(ref.name)
        if held is None:
            missing = Evidence("note", f"The check {ref.name} is not there.")
            return _verdict(ref, "unknown", missing, tainted=False)
        if held.hash != ref.hash:
            changed = Evidence(
                "note", "The check changed after this occurrence was claimed."
            )
            return _verdict(ref, "unknown", changed, tainted=False)
        # From here the check has read the reply, as a script that reads it.
        outcome = held.outcomes.get(result.reply)
        if outcome is None:
            silent = Evidence("note", "The check gave no evidence.")
            return _verdict(ref, "unknown", silent, tainted=True)
        said = Evidence("output", f"The reply was judged {outcome}.")
        return _verdict(ref, outcome, said, tainted=True)


def _verdict(
    ref: CheckRef, outcome: CheckOutcome, evidence: Evidence, tainted: bool
) -> CheckVerdict:
    verdict = CheckVerdict(
        outcome=outcome,
        strength="necessary_only",
        measured="none",
        evidence=(evidence,),
        check_id=ref.name,
        check_hash=ref.hash,
        tainted=tainted,
    )
    problems = verdict_problems(verdict)
    if problems:
        raise ValueError(f"the fake check made a verdict that breaks: {problems}")
    return verdict
