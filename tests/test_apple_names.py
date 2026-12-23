"""macOS's name finder: how its failures come back, and the real one on a Mac."""

import asyncio
from collections.abc import Sequence

import pytest

from lamplighter.adapters import AppleNameFinder
from lamplighter.ports import Failure
from tests.made_up_osascript import python

RUNS = ["Grant Hollis", "Red Hat", "Renée Dubois"]


@pytest.mark.parametrize(
    "program",
    [
        # `osascript` killed by a crash writes nothing at all.
        python("import os; os.abort()"),
        python("import sys; print('[]'); sys.exit(1)"),
        python("print('Grant Hollis')"),
        ("/nowhere/osascript",),
    ],
    ids=["crash", "error", "not a list", "no program"],
)
def test_a_finder_that_fails_never_says_that_no_one_was_found(
    program: Sequence[str],
) -> None:
    got = asyncio.run(AppleNameFinder(program).people_in(RUNS))
    assert isinstance(got, Failure)
    assert (got.kind, got.effect) == ("unavailable", "none")
    assert "Hollis" not in got.message


def test_the_finder_is_given_each_run_inside_a_sentence() -> None:
    repeats = python("import sys; print(sys.stdin.read())")
    given = asyncio.run(AppleNameFinder(repeats).people_in(["Grant Hollis"]))
    assert given == ("My neighbour Grant Hollis is a doctor.",)


@pytest.mark.mac
def test_the_real_finder_tells_people_from_other_words() -> None:
    found = asyncio.run(AppleNameFinder().people_in(RUNS))
    assert found == ("Grant Hollis", "Renée Dubois")
    assert asyncio.run(AppleNameFinder().people_in([])) == ()
