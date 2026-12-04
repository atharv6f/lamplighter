"""A memory probe: a question with a known answer, and how its reply is graded. Pure.

A reply is graded by its words alone, in code, so a grade never depends
on a model's judgement and the same reply always gets the same grade.
"""

from dataclasses import dataclass
from typing import Literal

type ProbeKind = Literal["listed", "recalled", "updated", "unknown"]

PROBE_KINDS: tuple[ProbeKind, ...] = ("listed", "recalled", "updated", "unknown")
# The word a reply must hold when nothing saved answers the question.
UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Probe:
    """One question of a probe set.

    `listed` asks a fact the memory index lists, `recalled` one only the
    recall tool reaches, `updated` one that replaced an older fact, whose
    old answer is in `forbid`, and `unknown` one nothing saved answers.
    Any one phrase of `expect` passes, and any one of `forbid` fails.
    """

    id: str
    kind: ProbeKind
    question: str
    expect: tuple[str, ...]
    forbid: tuple[str, ...]


def probe_message(question: str) -> str:
    """Give the one message a probe's session is sent."""
    return (
        f"{question}\n"
        "Answer in one short line. If you do not know, answer exactly: UNKNOWN"
    )


def probe_passes(probe: Probe, reply: str) -> bool:
    """Say whether the reply passes the probe, compared case-folded."""
    said = reply.casefold()
    if any(phrase.casefold() in said for phrase in probe.forbid):
        return False
    if probe.kind == "unknown":
        return UNKNOWN in said
    # A reply that says it does not know has not answered, whatever else
    # it holds, so a hedge that names a guess does not pass.
    return UNKNOWN not in said and any(
        phrase.casefold() in said for phrase in probe.expect
    )
