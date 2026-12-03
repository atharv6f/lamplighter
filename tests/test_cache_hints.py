"""Where a request asks the provider to store its start: each row of the table."""

import pytest

from lamplighter.core.cache_hints import hints_for
from lamplighter.ports import CacheHint

SYSTEM = CacheHint("system", 2)
LAST = CacheHint("message", 9)
THIRD = CacheHint("message", 7)


@pytest.mark.parametrize(
    ("most", "hints"),
    [
        (0, ()),
        (1, (LAST,)),
        (2, (SYSTEM, LAST)),
        (3, (SYSTEM, THIRD, LAST)),
        (4, (SYSTEM, THIRD, LAST)),
    ],
)
def test_each_row_of_the_hint_table(most: int, hints: tuple[CacheHint, ...]) -> None:
    assert hints_for(most, 3, 10) == hints


@pytest.mark.parametrize(
    ("messages", "hints"),
    [
        (0, (SYSTEM,)),
        (1, (SYSTEM, CacheHint("message", 0))),
        (2, (SYSTEM, CacheHint("message", 1))),
        (3, (SYSTEM, CacheHint("message", 0), CacheHint("message", 2))),
    ],
)
def test_a_request_too_short_for_the_third_hint_has_none(
    messages: int, hints: tuple[CacheHint, ...]
) -> None:
    assert hints_for(4, 3, messages) == hints


def test_no_system_text_gives_no_system_hint() -> None:
    assert hints_for(4, 0, 3) == (CacheHint("message", 0), CacheHint("message", 2))
