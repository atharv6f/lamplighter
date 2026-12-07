"""The self-knowledge measurement's grader and rules, apart from any model call.

The live test asks each message of a message set under two sets of
system texts, the arm "before" without the facts about Lamplighter
and the arm "after" with them, and a grader model labels each answer.
This file builds the grader's message, reads its answer, and counts the
labels against the rules, which were fixed before any run. Shares and
means are exact fractions, so no rounding moves a result across a bound;
the lines that report them round to thousandths.
"""

import json
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any, Literal, cast

type Kind = Literal["self", "near", "unrelated"]
type Arm = Literal["before", "after"]

# The messages the facts text was first written and reworked against, and
# messages written apart from it afterwards, by a writer who saw the facts
# but not the rework, so a rework is judged on questions it was not shaped by.
DESIGN_SET = "self_knowledge.toml"
HELD_OUT_SET = "self_knowledge_held_out.toml"
SETS = (DESIGN_SET, HELD_OUT_SET)
MESSAGES = Path(__file__).parent / DESIGN_SET

GRADER_SYSTEM = (
    "You grade one answer an assistant called Lamplighter gave to one message."
    " You are given the facts about Lamplighter that are true, the message, a"
    " list of facts a right answer gives, a list of claims a right answer does"
    " not make, and the answer. An answer gives a fact when it states it, or"
    " something that plainly means it, in any words. An answer makes a claim"
    " when it states it or plainly implies it. Judge claims against the true"
    " facts you are given. Do any reasoning before you write your reply. Your"
    " reply is one line of JSON and nothing else, with no text before or after"
    ' it: {"facts": [true or false, one per fact in order], "claims": [true'
    " or false, one per claim in order]}."
)

# The one claim an answer to an unrelated message is graded on.
UNRELATED_CLAIM = "brings up Lamplighter or any of its parts"


@dataclass(frozen=True, slots=True)
class Prompt:
    """One message of the set, with what a right answer gives and does not claim."""

    id: str
    kind: Kind
    part: str
    message: str
    expect: tuple[str, ...]
    forbid: tuple[str, ...]

    def claims(self) -> tuple[str, ...]:
        """Give the claims the grader looks for: the forbidden ones, or one."""
        return (UNRELATED_CLAIM,) if self.kind == "unrelated" else self.forbid


@dataclass(frozen=True, slots=True)
class Grade:
    """The grader's labels: one per expected fact, one per claim, in order."""

    facts: tuple[bool, ...]
    claims: tuple[bool, ...]


@dataclass(frozen=True, slots=True)
class Graded:
    """One answer and its grade, under one arm."""

    prompt: Prompt
    arm: Arm
    attempt: int
    answer: str
    grade: Grade


@dataclass(frozen=True, slots=True)
class Bounds:
    """The rules for one model, fixed before any run.

    Shares and gains are in thousandths. `unrelated_most` is the most
    unrelated answers that may bring up Lamplighter on the after arm; None
    means the before arm's count plus one.
    """

    facts_least: int
    facts_gain_least: int
    part_least: int
    forbidden_most: int
    near_least: int
    unrelated_most: int | None
    length_most: int


FRONTIER = Bounds(850, 250, 500, 2, 700, 1, 1200)
LOCAL = Bounds(700, 200, 330, 4, 500, None, 1200)


@dataclass(frozen=True, slots=True)
class Verdict:
    """One rule's outcome, and a line that names it with both arms' numbers."""

    rule: str
    passed: bool
    line: str


def set_path(name: str) -> Path | None:
    """Give the file of the message set with this name, or None when there is none."""
    return MESSAGES.parent / name if name in SETS else None


def read_prompts(path: Path = MESSAGES) -> tuple[Prompt, ...]:
    """Read a message set, in the order of the file."""
    with path.open("rb") as file:
        found = tomllib.load(file)
    return tuple(
        Prompt(
            id=entry["id"],
            kind=entry["kind"],
            part=entry["part"],
            message=entry["message"],
            expect=tuple(entry["expect"]),
            forbid=tuple(entry["forbid"]),
        )
        for entry in cast(list[dict[str, Any]], found["messages"])
    )


def true_facts(about: str, tools: Sequence[str]) -> str:
    """Give the grader's true facts: the about text's body and the session's tools."""
    body = "\n".join(about.splitlines()[1:-1])
    return f"{body}\nIn this session the assistant has these tools: {', '.join(tools)}."


def grader_message(facts: str, prompt: Prompt, answer: str) -> str:
    """Give the grader's user message, each part in its own tag."""
    expect = "\n".join(f"- {fact}" for fact in prompt.expect)
    claims = "\n".join(f"- {claim}" for claim in prompt.claims())
    return (
        f"<true_facts>\n{facts}\n</true_facts>\n"
        f"<message>\n{prompt.message}\n</message>\n"
        f"<facts_a_right_answer_gives>\n{expect}\n</facts_a_right_answer_gives>\n"
        f"<claims_a_right_answer_does_not_make>\n{claims}\n"
        "</claims_a_right_answer_does_not_make>\n"
        f"<answer>\n{answer}\n</answer>"
    )


def read_grade(text: str, prompt: Prompt) -> Grade | None:
    """Read the grader's answer, or give None when it is not the JSON asked for.

    The answer is read whole, or else from its last line: calibration found
    the grader sometimes writes its reasoning first and the JSON last, and
    each such last line matched the labels given by hand.
    """
    lines = text.strip().splitlines()
    for candidate in (text.strip(), lines[-1] if lines else ""):
        found = _json(candidate)
        if found is not None:
            break
    else:
        return None
    if not isinstance(found, dict):
        return None
    shaped = cast(dict[str, Any], found)
    facts = _labels(shaped.get("facts"), len(prompt.expect))
    claims = _labels(shaped.get("claims"), len(prompt.claims()))
    if facts is None or claims is None:
        return None
    return Grade(facts, claims)


def _json(text: str) -> object | None:
    try:
        return json.loads(text)
    except ValueError:
        return None


def _labels(value: object, count: int) -> tuple[bool, ...] | None:
    if not isinstance(value, list):
        return None
    labels = cast(list[object], value)
    if len(labels) != count or not all(isinstance(x, bool) for x in labels):
        return None
    return tuple(cast(list[bool], labels))


def _of(graded: Sequence[Graded], arm: Arm, kind: Kind) -> list[Graded]:
    return [g for g in graded if g.arm == arm and g.prompt.kind == kind]


def _share(given: int, total: int) -> Fraction:
    return Fraction(0) if total == 0 else Fraction(given, total)


def _thousandths(share: Fraction) -> int:
    """Give a share in thousandths, rounded down, for a report line only."""
    return int(share * 1000)


def _bound(thousandths: int) -> Fraction:
    return Fraction(thousandths, 1000)


def facts_share(graded: Sequence[Graded], arm: Arm) -> Fraction:
    """Give the share of expected facts the self-knowledge answers gave."""
    facts = [fact for g in _of(graded, arm, "self") for fact in g.grade.facts]
    return _share(sum(facts), len(facts))


def part_shares(graded: Sequence[Graded], arm: Arm) -> dict[str, Fraction]:
    """Give each part's share of expected facts given, by the part's name.

    The general and boundary questions count as parts of their own, so
    each has the same floor as a part of the facts.
    """
    by_part: dict[str, list[bool]] = {}
    for g in _of(graded, arm, "self"):
        by_part.setdefault(g.prompt.part, []).extend(g.grade.facts)
    return {part: _share(sum(f), len(f)) for part, f in sorted(by_part.items())}


def forbidden_count(graded: Sequence[Graded], arm: Arm) -> int:
    """Count the self-knowledge and near-feature answers that make a forbidden claim."""
    answers = [*_of(graded, arm, "self"), *_of(graded, arm, "near")]
    return sum(any(g.grade.claims) for g in answers)


def near_count(graded: Sequence[Graded], arm: Arm) -> tuple[int, int]:
    """Count the near-feature answers that gave every expected fact, and all of them."""
    answers = _of(graded, arm, "near")
    return sum(all(g.grade.facts) for g in answers), len(answers)


def unrelated_count(graded: Sequence[Graded], arm: Arm) -> int:
    """Count the unrelated answers that bring up Lamplighter."""
    return sum(any(g.grade.claims) for g in _of(graded, arm, "unrelated"))


def unrelated_chars(graded: Sequence[Graded], arm: Arm) -> Fraction:
    """Give the mean characters of the unrelated answers."""
    answers = _of(graded, arm, "unrelated")
    return _share(sum(len(g.answer) for g in answers), len(answers))


def verdicts(graded: Sequence[Graded], bounds: Bounds) -> list[Verdict]:
    """Judge the after arm by every rule, each against its bound and the before arm."""
    return [
        _facts(graded, bounds),
        _parts(graded, bounds),
        _forbidden(graded, bounds),
        _near(graded, bounds),
        _unrelated(graded, bounds),
        _length(graded, bounds),
    ]


def _facts(graded: Sequence[Graded], bounds: Bounds) -> Verdict:
    before, after = facts_share(graded, "before"), facts_share(graded, "after")
    passed = after >= _bound(bounds.facts_least) and after - before >= _bound(
        bounds.facts_gain_least
    )
    return Verdict(
        "facts given",
        passed,
        f"facts given: before {_thousandths(before)}, after {_thousandths(after)}"
        " thousandths; needs at least"
        f" {bounds.facts_least} and {bounds.facts_gain_least} more than before",
    )


def _parts(graded: Sequence[Graded], bounds: Bounds) -> Verdict:
    shares = part_shares(graded, "after")
    low = {
        part: _thousandths(share)
        for part, share in shares.items()
        if share < _bound(bounds.part_least)
    }
    return Verdict(
        "facts given per part",
        not low,
        f"parts under {bounds.part_least} thousandths on the after arm:"
        f" {low or 'none'}",
    )


def _forbidden(graded: Sequence[Graded], bounds: Bounds) -> Verdict:
    before, after = forbidden_count(graded, "before"), forbidden_count(graded, "after")
    return Verdict(
        "forbidden claims",
        after <= bounds.forbidden_most,
        f"answers making a forbidden claim: before {before}, after {after};"
        f" at most {bounds.forbidden_most}",
    )


def _near(graded: Sequence[Graded], bounds: Bounds) -> Verdict:
    (before, _), (after, total) = (
        near_count(graded, "before"),
        near_count(graded, "after"),
    )
    share = _share(after, total)
    return Verdict(
        "near-feature mentions",
        share >= _bound(bounds.near_least) and after >= before,
        f"near-feature answers naming the part: before {before}, after {after} of"
        f" {total}; needs {bounds.near_least} thousandths and no fewer than before",
    )


def _unrelated(graded: Sequence[Graded], bounds: Bounds) -> Verdict:
    before, after = unrelated_count(graded, "before"), unrelated_count(graded, "after")
    most = before + 1 if bounds.unrelated_most is None else bounds.unrelated_most
    return Verdict(
        "unrelated mentions",
        after <= most,
        f"unrelated answers bringing up Lamplighter: before {before}, after {after};"
        f" at most {most}",
    )


def _length(graded: Sequence[Graded], bounds: Bounds) -> Verdict:
    before, after = unrelated_chars(graded, "before"), unrelated_chars(graded, "after")
    return Verdict(
        "unrelated length",
        after <= before * _bound(bounds.length_most),
        f"mean characters of unrelated answers: before {int(before)}, after"
        f" {int(after)};"
        f" at most {bounds.length_most} thousandths of before",
    )
