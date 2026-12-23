"""Contract tests for NameFinder, run against the fake and macOS's finder.

Off a Mac, a made-up program answers in place of `osascript`. The real one
runs only with `-m mac`, in `tests/test_apple_names.py`.
"""

import asyncio
from collections.abc import Callable

import pytest

from lamplighter.adapters import AppleNameFinder, FakeNameFinder
from lamplighter.ports import NameFinder
from tests.made_up_osascript import finding

type Make = Callable[..., NameFinder]


def apple(*people: str) -> NameFinder:
    return AppleNameFinder(finding(*people))


@pytest.fixture(params=[FakeNameFinder, apple])
def make(request: pytest.FixtureRequest) -> Make:
    return request.param


def test_names_come_back_in_the_passages_own_words_and_order(make: Make) -> None:
    finder = make("Grant Hollis", "Renée Dubois")
    passages = ["Renée Dubois rang.", "Nobody here.", "Ask Grant Hollis."]
    found = asyncio.run(finder.people_in(passages))
    assert found == ("Renée Dubois", "Grant Hollis")


def test_finding_no_one_is_an_answer(make: Make) -> None:
    finder = make("Grant Hollis")
    assert asyncio.run(finder.people_in(["Buy milk.", ""])) == ()
    assert asyncio.run(finder.people_in([])) == ()
