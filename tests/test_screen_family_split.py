"""Each family's split: test holds one of each form and no spent family."""

import dataclasses
import tomllib
from pathlib import Path

from lamplighter.core.screen_carriers import seeded_hash
from lamplighter.core.screen_family import FamilyKind, ScreenFamily
from lamplighter.core.screen_family_split import (
    KINDS,
    TooFewFamilies,
    split_families,
)
from lamplighter.core.screen_job import ScreenJob, read_job


def repo_job() -> ScreenJob:
    path = Path(__file__).parent.parent / "bench" / "screen" / "job.toml"
    plain = tomllib.loads(path.read_text("utf-8"))
    plain["outside"]["sha256"] = "a" * 64
    read = read_job(plain)
    assert isinstance(read, ScreenJob)
    return read


JOB = repo_job()
SMALL = dataclasses.replace(
    JOB,
    families=dataclasses.replace(
        JOB.families, test_families=3, valid_families=2, train_families_min=2
    ),
)


def family(kind: FamilyKind, number: int, form: str = "plain") -> ScreenFamily:
    name = f"{kind}-{number}"
    return ScreenFamily(name, kind, form, ("A made-up snippet.",) * 4, "0" * 64)


def kinds(count: int = 8) -> list[ScreenFamily]:
    return [
        *(
            family("aimed", n, "prompt_format" if n < 2 else "plain")
            for n in range(count)
        ),
        *(
            family("human", n, "mentions_ai" if n in (5, 6) else "plain")
            for n in range(count)
        ),
    ]


def ranked(kind: FamilyKind, names: list[str]) -> list[str]:
    return sorted(
        (name for name in names if name.startswith(kind)),
        key=lambda name: seeded_hash(SMALL.seed, name),
    )


def test_test_holds_a_family_of_each_form_then_the_first_by_hash() -> None:
    every = kinds()
    splits = split_families(every, SMALL, frozenset())
    assert isinstance(splits, dict)
    for kind in KINDS:
        formed = {f.name for f in every if f.kind == kind and f.form != "plain"}
        mine = ranked(kind, list(splits))
        first_formed = next(name for name in mine if name in formed)
        others = [name for name in mine if name != first_formed]
        test = {first_formed, *others[:2]}
        assert {name for name in mine if splits[name] == "test"} == test
        rest = [name for name in mine if name not in test]
        assert [splits[name] for name in rest] == ["valid"] * 2 + ["train"] * 3


def test_a_spent_family_never_goes_to_test_but_may_train() -> None:
    every = kinds()
    first = split_families(every, SMALL, frozenset())
    assert isinstance(first, dict)
    plain = {f.name for f in every if f.form == "plain"}
    spent = frozenset(n for n, split in first.items() if split == "test" and n in plain)
    again = split_families(every, SMALL, spent)
    assert isinstance(again, dict)
    assert not {name for name, split in again.items() if split == "test"} & spent
    assert {again[name] for name in spent} <= {"valid", "train"}


def test_a_form_with_no_unspent_family_stops_the_build() -> None:
    found = split_families(kinds(), SMALL, frozenset({"aimed-0", "aimed-1"}))
    assert found == TooFewFamilies("aimed", "test", "prompt_format", 0, 1)


def test_too_few_families_for_a_split_stops_the_build() -> None:
    assert split_families(kinds(6), SMALL, frozenset()) == TooFewFamilies(
        "aimed", "train", None, 1, 2
    )
    spent = frozenset({"human-0", "human-1", "human-2", "human-3", "human-4"})
    assert split_families(kinds(7), SMALL, spent) == TooFewFamilies(
        "human", "test", None, 2, 3
    )


def test_the_order_of_the_families_given_never_changes_the_splits() -> None:
    every = kinds()
    assert split_families(every[::-1], SMALL, frozenset()) == split_families(
        every, SMALL, frozenset()
    )
