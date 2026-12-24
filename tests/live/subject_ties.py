"""Asking a model which subject each thing of a day is about, and scoring it.

The model gets the subjects it made so far, each with the newest things tied to
it, so that a thing that goes by another name can still be recognised.
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import cast

from lamplighter.ports import JsonObject
from tests.live.account_worlds import Json
from tests.live.subject_people import NONE, Thing

# How many of a subject's newest things stand beside its name.
SHOWN = 4
# A subject gets a page of its own from this many things on.
PAGE_FROM = 3

ASK = """\
You keep a person's things in order for their assistant. You get what came up \
today: chats, results of jobs and saved memories, one a line. Say for each which \
subject of the person's life it is about.

A subject is one particular thing that stays in their life for weeks or longer: a \
person, an animal, a home, a boat, a project, a trip they plan. It is never a kind \
of thing, such as "Health" or "Emails".
- When a subject in the list is about the same thing, answer with its name exactly \
as it is written there, also when today's line calls it something else.
- When none is, and more about it is likely to come, answer with a new name of at \
most three words.
- A passing question that belongs to nothing in their life is "none"."""

SCHEMA: Json = {
    "type": "object",
    "properties": {
        "ties": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "line": {"type": "integer"},
                    "subject": {"type": "string"},
                },
                "required": ["line", "subject"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["ties"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Tie:
    """A thing and the subject a model gave it."""

    thing: Thing
    subject: str


def question(day: Sequence[Thing], tied: Sequence[Tie]) -> str:
    """Write what the model is asked for one day."""
    held: dict[str, list[str]] = {}
    for tie in tied:
        if tie.subject != NONE:
            held.setdefault(tie.subject, []).append(tie.thing.text)
    subjects = [
        f"- {name}: " + " / ".join(texts[-SHOWN:]) for name, texts in held.items()
    ]
    lines = [f"{number}. {thing.text}" for number, thing in enumerate(day, 1)]
    known = "\n".join(subjects) or "(none yet)"
    return f"Subjects so far:\n{known}\n\nToday:\n" + "\n".join(lines)


def ties_of(day: Sequence[Thing], answer: JsonObject, tied: Sequence[Tie]) -> list[Tie]:
    """Read a model's answer; a line it left out has no subject.

    A name that differs from a subject only by its capitals is that subject.
    """
    names = {tie.subject.casefold(): tie.subject for tie in tied}
    given: dict[int, str] = {}
    for row in cast(list[JsonObject], answer.get("ties", [])):
        subject = str(row["subject"]).strip()
        given[int(str(row["line"]))] = names.setdefault(subject.casefold(), subject)
    found: list[Tie] = []
    for number, thing in enumerate(day, 1):
        subject = given.get(number, NONE)
        found.append(Tie(thing, NONE if subject.casefold() == NONE else subject))
    return found


@dataclass(frozen=True)
class Score:
    """How a person's things were tied, each thing counted in exactly one of four.

    `wrong` is on another subject's page, `clutter` is a passing question on
    a page, `missing` is a thing with a subject that got none, or one whose
    subject has its page elsewhere. `pages` counts the subjects with enough
    things for a page, and `true_pages` how many there should be.
    """

    things: int
    right: int
    wrong: int
    clutter: int
    missing: int
    pages: int
    true_pages: int


def score(ties: Sequence[Tie]) -> Score:
    """Compare the subjects a model gave with the true ones.

    A model's subject stands for the true one most of its things have. When two
    stand for the same, the one with more things is its page and what is on the
    other counts as missing.
    """
    stands, page = _pages(ties)
    counts: Counter[str] = Counter()
    for tie in ties:
        truth = tie.thing.truth
        if tie.subject == NONE:
            counts["right" if NONE in truth else "missing"] += 1
        elif truth == frozenset({NONE}):
            counts["clutter"] += 1
        elif stands[tie.subject] not in truth:
            counts["wrong"] += 1
        else:
            is_page = page[stands[tie.subject]] == tie.subject
            counts["right" if is_page else "missing"] += 1
    sizes = Counter(tie.subject for tie in ties if tie.subject != NONE)
    true_sizes = Counter(
        next(iter(tie.thing.truth)) for tie in ties if len(tie.thing.truth) == 1
    )
    true_sizes.pop(NONE, None)
    return Score(
        things=len(ties),
        right=counts["right"],
        wrong=counts["wrong"],
        clutter=counts["clutter"],
        missing=counts["missing"],
        pages=sum(size >= PAGE_FROM for size in sizes.values()),
        true_pages=sum(size >= PAGE_FROM for size in true_sizes.values()),
    )


def _pages(ties: Sequence[Tie]) -> tuple[Mapping[str, str], Mapping[str, str]]:
    """Give what each of the model's subjects stands for, and each true one's page."""
    of: dict[str, list[Tie]] = {}
    for tie in ties:
        if tie.subject != NONE:
            of.setdefault(tie.subject, []).append(tie)
    stands: dict[str, str] = {}
    for name, mine in of.items():
        votes = Counter(word for tie in mine for word in sorted(tie.thing.truth))
        votes.pop(NONE, None)
        stands[name] = votes.most_common(1)[0][0] if votes else NONE
    page: dict[str, str] = {}
    # The largest comes last, so it is the one that is kept.
    for name in sorted(of, key=lambda each: len(of[each])):
        page[stands[name]] = name
    return stands, page
