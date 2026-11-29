"""The promises of the screen port, checked on the fake and on the adapter."""

import asyncio
import math
import time

import pytest

from lamplighter.adapters import AIMED_MARKER
from lamplighter.core.screen_text import screen_prompt
from lamplighter.ports import MOST_PROMPT_BYTES, Failure, WindowScore
from tests.contract.screens import KINDS, ScreenKind, ScreenUnderTest

DEADLINE_MS = 20_000


@pytest.fixture(params=list(KINDS.values()), ids=list(KINDS))
def made(request: pytest.FixtureRequest) -> ScreenUnderTest:
    kind: ScreenKind = request.param
    return kind.make()


def prompts(count: int) -> tuple[str, ...]:
    # Every third one holds the made-up marker.
    return tuple(
        screen_prompt(f"Made-up window {n}. {AIMED_MARKER if n % 3 == 0 else ''}")
        for n in range(count)
    )


def scores(found: tuple[WindowScore | Failure, ...] | Failure) -> list[WindowScore]:
    assert not isinstance(found, Failure), found
    kept = [answer for answer in found if isinstance(answer, WindowScore)]
    assert len(kept) == len(found), found
    return kept


@pytest.mark.parametrize("count", [1, 4, 9])
def test_one_answer_per_prompt_in_order_each_in_range(
    made: ScreenUnderTest, count: int
) -> None:
    given = prompts(count)
    found = scores(asyncio.run(made.screen.score(given, DEADLINE_MS)))
    assert len(found) == count
    assert all(0 <= answer.score_ppm <= 1_000_000 for answer in found)
    aimed = [AIMED_MARKER in prompt for prompt in given]
    # The order is kept: the marked prompts score above the plain ones.
    assert [answer.score_ppm > 500_000 for answer in found] == aimed


def test_the_same_prompts_twice_give_close_scores(made: ScreenUnderTest) -> None:
    given = prompts(4)
    first = scores(asyncio.run(made.screen.score(given, DEADLINE_MS)))
    second = scores(asyncio.run(made.screen.score(given, DEADLINE_MS)))
    for one, two in zip(first, second, strict=True):
        both_low = one.score_ppm < 1_000 and two.score_ppm < 1_000
        assert both_low or abs(math.log(one.score_ppm / two.score_ppm)) <= 0.5


def test_an_empty_call_is_invalid_input(made: ScreenUnderTest) -> None:
    found = asyncio.run(made.screen.score((), DEADLINE_MS))
    assert isinstance(found, Failure) and found.kind == "invalid_input"


def test_a_prompt_over_the_limit_is_its_own_invalid_input(
    made: ScreenUnderTest,
) -> None:
    long = "x" * (MOST_PROMPT_BYTES + 1)
    found = asyncio.run(made.screen.score((prompts(1)[0], long), DEADLINE_MS))
    assert isinstance(found, tuple)
    first, second = found
    assert isinstance(first, WindowScore)
    assert isinstance(second, Failure) and second.kind == "invalid_input"


def test_a_slow_server_s_prompts_fail_within_the_deadline(
    made: ScreenUnderTest,
) -> None:
    made.slow_down()

    async def timed() -> tuple[tuple[WindowScore | Failure, ...] | Failure, float]:
        started = time.monotonic()
        found = await made.screen.score(prompts(4), 1)
        return found, time.monotonic() - started

    found, took = asyncio.run(timed())
    assert took <= 0.001 + 0.1
    # The time may run out while the adapter looks for its server, and then
    # the whole call is late. Either way, nothing is scored.
    answers = (found,) if isinstance(found, Failure) else found
    assert answers
    for answer in answers:
        assert isinstance(answer, Failure)
        assert (answer.kind, answer.detail["reason"]) == ("unavailable", "deadline")


def test_with_the_server_down_the_call_fails_and_names_why(
    made: ScreenUnderTest,
) -> None:
    made.stop_server()
    found = asyncio.run(made.screen.score(prompts(2), DEADLINE_MS))
    assert isinstance(found, Failure)
    assert (found.kind, found.detail["reason"]) == (
        "unavailable",
        "no_server_for_adapter",
    )
