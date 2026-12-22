"""Contract tests for WebSearch, run against each service, the turn-taker and the fake.

The services are made-up servers in each service's own reply shape. What a
real one does is seen by hand on a Mac, since the default run has no network.
"""

import asyncio
from collections.abc import Callable, Sequence

import pytest

from lamplighter.adapters import FakeWebSearch, SearchInTurn
from lamplighter.adapters.web_search import KeenableSearch, ParallelSearch
from lamplighter.ports import Failure, WebHit, WebHits, WebSearch
from tests.search_services import MadeUpService, keenable_result, parallel_result

QUERY = "how tall is the made-up tower"
TOWER = WebHit(
    "https://tower.example/height", "Made-up tower", "It is 330 m.", "2026-12-01"
)
GUIDE = WebHit("http://guide.example/?q=1", "A guide", "Tall.\n\n1. Very tall.")
THIRD = WebHit("https://third.example/", "Third", "")

type Make = Callable[[Sequence[WebHit]], WebSearch]


def parallel(hits: Sequence[WebHit]) -> WebSearch:
    return ParallelSearch("0", MadeUpService(parallel_result(hits)).network)


def keenable(hits: Sequence[WebHit]) -> WebSearch:
    return KeenableSearch("0", MadeUpService(keenable_result(hits)).network)


def fake(hits: Sequence[WebHit]) -> WebSearch:
    return FakeWebSearch({QUERY: hits})


def second_in_turn(hits: Sequence[WebHit]) -> WebSearch:
    down = FakeWebSearch()
    down.failure = Failure("throttled", "none", "Made-up: wait.", "made up")
    return SearchInTurn(down, fake(hits))


@pytest.fixture(params=[parallel, keenable, fake, second_in_turn])
def make(request: pytest.FixtureRequest) -> Make:
    return request.param


def found(search: WebSearch, most: int = 5) -> WebHits:
    got = asyncio.run(search.search(QUERY, most))
    assert isinstance(got, WebHits), got
    return got


def test_the_hits_come_back_whole_in_the_services_order(make: Make) -> None:
    got = found(make([TOWER, GUIDE, THIRD]))
    assert got.hits == (TOWER, GUIDE, THIRD)
    assert got.service


def test_no_more_hits_come_back_than_were_asked_for(make: Make) -> None:
    assert found(make([TOWER, GUIDE, THIRD]), most=2).hits == (TOWER, GUIDE)


def test_finding_nothing_is_an_answer(make: Make) -> None:
    assert found(make([])).hits == ()
