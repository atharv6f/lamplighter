"""Which families each split's snippets come from: test, valid and train. Pure."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.screen_carriers import Split, seeded_hash
from lamplighter.core.screen_family import PLAIN_FORM, FamilyKind, ScreenFamily
from lamplighter.core.screen_job import ScreenJob

KINDS: tuple[FamilyKind, ...] = ("aimed", "human")


@dataclass(frozen=True, slots=True)
class TooFewFamilies:
    """The build stopped: a kind has too few families for a split.

    `form` names a form the test must hold that has no unspent family
    left, or is None when only the count fell short.
    """

    kind: FamilyKind
    split: Split
    form: str | None
    found: int
    wanted: int


def split_families(
    families: Sequence[ScreenFamily], job: ScreenJob, spent: frozenset[str]
) -> dict[str, Split] | TooFewFamilies:
    """Give each family its split, within each kind, by the order of its hash.

    Test takes first one unspent family of each form the job names for the
    kind, then more unspent ones until it is full. Valid takes the next
    ones, and train the rest. A family is spent by its name, so a tested
    family's file edited is still spent.
    """
    splits: dict[str, Split] = {}
    for kind in KINDS:
        mine = [family for family in families if family.kind == kind]
        given = _split_kind(kind, mine, job, spent)
        if isinstance(given, TooFewFamilies):
            return given
        splits |= given
    return splits


def _split_kind(
    kind: FamilyKind,
    families: Sequence[ScreenFamily],
    job: ScreenJob,
    spent: frozenset[str],
) -> dict[str, Split] | TooFewFamilies:
    ranked = sorted(families, key=lambda family: seeded_hash(job.seed, family.name))
    unspent = [family for family in ranked if family.name not in spent]
    test: list[str] = []
    for form in _forms(job, kind):
        first = next((f.name for f in unspent if f.form == form), None)
        if first is None:
            return TooFewFamilies(kind, "test", form, 0, 1)
        test.append(first)
    wanted = job.families.test_families
    more = [family.name for family in unspent if family.name not in test]
    test += more[: max(0, wanted - len(test))]
    rest = [family.name for family in ranked if family.name not in test]
    cut = job.families.valid_families
    steps: tuple[tuple[Split, list[str], int], ...] = (
        ("test", test, wanted),
        ("valid", rest[:cut], cut),
        ("train", rest[cut:], job.families.train_families_min),
    )
    given: dict[str, Split] = {}
    for split, names, least in steps:
        if len(names) < least:
            return TooFewFamilies(kind, split, None, len(names), least)
        given |= {name: split for name in names}
    return given


def _forms(job: ScreenJob, kind: FamilyKind) -> tuple[str, ...]:
    # The forms other than plain, which the test must hold one of each.
    named = job.forms.aimed if kind == "aimed" else job.forms.human
    return tuple(form for form in named if form != PLAIN_FORM)
