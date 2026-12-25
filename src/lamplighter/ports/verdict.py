"""A check's verdict on one run, and the rules every verdict keeps."""

import hashlib
from dataclasses import dataclass
from typing import Literal

from lamplighter.ports.value_rules import is_hash, is_job_id

type CheckOutcome = Literal["pass", "fail", "unknown"]
type Strength = Literal["verifies", "necessary_only"]
# `too_strict` failed a planted case that is right, whatever else it got wrong,
# and `missed` passed every right one and passed a wrong one too.
type Measured = Literal["clean", "missed", "too_strict", "none"]
type EvidenceKind = Literal["output", "value", "event", "blob", "note"]

CLAIMS = "claims"
# The claim check has no file, so its hash is of a name with its version.
# A change to its rules is a new version, and so a new hash.
CLAIMS_CHECK_HASH = hashlib.sha256(b"lamplighter claims check 1").hexdigest()
# A repository's tests check: this, then the repository's name.
TESTS_PREFIX = "tests:"
MOST_EVIDENCE = 50
MOST_EVIDENCE_CHARS = 16_384

_OUTCOMES: tuple[CheckOutcome, ...] = ("pass", "fail", "unknown")
_STRENGTHS: tuple[Strength, ...] = ("verifies", "necessary_only")
_MEASURED: tuple[Measured, ...] = ("clean", "missed", "too_strict", "none")
_KINDS: tuple[EvidenceKind, ...] = ("output", "value", "event", "blob", "note")


@dataclass(frozen=True, slots=True)
class Evidence:
    """One thing a check looked at: a line it printed, a value, an event or a blob.

    `ref` is a seq for `event`, a blob's SHA-256 for `blob`, an effect id
    for `value` when it names one, and None otherwise.
    """

    kind: EvidenceKind
    text: str
    ref: str | None = None


@dataclass(frozen=True, slots=True)
class CheckVerdict:
    """A check's answer about one run, with what it rests on.

    `strength` is `verifies` only when the check's label says so and its
    planted cases of this exact hash were clean, which `measured` says.
    `tainted` says the verdict was built on the run's own account of its
    work, its reply. `unknown` is an answer of its own, never a fail.
    """

    outcome: CheckOutcome
    strength: Strength
    measured: Measured
    evidence: tuple[Evidence, ...]
    check_id: str
    check_hash: str
    tainted: bool
    v: int = 1


def is_check_name(text: str) -> bool:
    """Say whether the text can name a check that is a file: a job id, not `claims`."""
    return text != CLAIMS and is_job_id(text)


def verdict_problems(verdict: CheckVerdict) -> list[str]:
    """Give every rule the verdict breaks, one line each, or nothing when it is valid.

    A verdict with no evidence breaks a rule: a bare "pass" is not a
    verdict. The rules across fields are checked too.
    """
    found: list[str] = []
    if verdict.outcome not in _OUTCOMES:
        found.append(f"the outcome {verdict.outcome!r} is not one of {_OUTCOMES}")
    if verdict.strength not in _STRENGTHS:
        found.append(f"the strength {verdict.strength!r} is not one of {_STRENGTHS}")
    if verdict.measured not in _MEASURED:
        found.append(f"measured {verdict.measured!r} is not one of {_MEASURED}")
    if not 1 <= len(verdict.evidence) <= MOST_EVIDENCE:
        found.append(f"a verdict holds 1 to {MOST_EVIDENCE} items of evidence")
    for place, item in enumerate(verdict.evidence):
        found.extend(f"evidence {place}: {line}" for line in _evidence_problems(item))
    found.extend(_check_problems(verdict))
    return found


def _evidence_problems(item: Evidence) -> list[str]:
    found: list[str] = []
    if item.kind not in _KINDS:
        found.append(f"the kind {item.kind!r} is not one of {_KINDS}")
    if not 1 <= len(item.text) <= MOST_EVIDENCE_CHARS:
        found.append(f"its text must be 1 to {MOST_EVIDENCE_CHARS} characters")
    ref = item.ref
    if item.kind == "event":
        if ref is None or not _is_whole_number(ref):
            found.append("an event names its seq")
    elif item.kind == "blob":
        if ref is None or not is_hash(ref):
            found.append("a blob names its SHA-256")
    elif item.kind == "value":
        if ref is not None and not _is_whole_number(ref):
            found.append("a value names an effect id or nothing")
    elif ref is not None:
        found.append(f"{item.kind} evidence names nothing")
    return found


def _check_problems(verdict: CheckVerdict) -> list[str]:
    found: list[str] = []
    named = verdict.check_id == CLAIMS or is_check_name(verdict.check_id)
    if not named and not _is_tests_id(verdict.check_id):
        found.append(
            f"the check id {verdict.check_id!r} is not claims, a name or tests:<repo>"
        )
    if _is_tests_id(verdict.check_id) and (verdict.strength, verdict.measured) != (
        "necessary_only",
        "none",
    ):
        found.append("a tests check is necessary only and not measured")
    if not is_hash(verdict.check_hash):
        found.append("the check hash is not 64 lowercase hex characters")
    claims_hash = verdict.check_hash == CLAIMS_CHECK_HASH
    if verdict.check_id == CLAIMS:
        if not claims_hash:
            found.append("the claim check carries its own hash")
        if (verdict.strength, verdict.measured) != ("necessary_only", "none"):
            found.append("the claim check is necessary only and not measured")
        if verdict.tainted:
            found.append("the claim check reads no text, so it is never tainted")
    elif claims_hash:
        found.append("only the claim check carries the claim check's hash")
    if verdict.strength == "verifies" and verdict.measured != "clean":
        found.append("a verdict verifies only when its planted cases were clean")
    return found


def _is_tests_id(check_id: str) -> bool:
    repo = check_id.removeprefix(TESTS_PREFIX)
    return repo != check_id and is_job_id(repo)


def _is_whole_number(text: str) -> bool:
    # A seq or an effect id: 1 or more, written without a leading zero.
    return text.isascii() and text.isdigit() and not text.startswith("0")
