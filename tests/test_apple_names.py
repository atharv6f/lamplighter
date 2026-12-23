"""macOS's name finder: how its failures come back, and the real one on a Mac."""

import asyncio
from collections.abc import Sequence

import pytest

from lamplighter.adapters import AppleNameFinder
from lamplighter.ports import Failure
from tests.made_up_osascript import python

LUNCH = "Lunch with Grant Hollis at Café Ägir 🍕 on Friday, then call Renée Dubois."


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
    got = asyncio.run(AppleNameFinder(program).people_in([LUNCH]))
    assert isinstance(got, Failure)
    assert (got.kind, got.effect) == ("unavailable", "none")
    assert "Hollis" not in got.message


@pytest.mark.mac
def test_the_real_finder_names_the_people_of_each_passage() -> None:
    passages = [LUNCH, "", "Restart Docker before the backup.", LUNCH]
    found = asyncio.run(AppleNameFinder().people_in(passages))
    assert found == ("Grant Hollis", "Renée Dubois") * 2
