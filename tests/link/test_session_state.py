"""A session's state: the first of the contract's rows that holds wins."""

import itertools

import pytest

from lamplighter.core.link import StateFacts, session_state
from lamplighter.ports.owner_records import SessionState


def _facts(**given: bool) -> StateFacts:
    facts = {"safe": False, "waiting": False, "carried": False, "asking": False}
    return StateFacts(**{**facts, "working": False, **given})


@pytest.mark.parametrize(
    ("given", "state"),
    [
        ({}, "idle"),
        ({"working": True}, "working"),
        ({"waiting": True}, "waiting"),
        ({"waiting": True, "carried": True, "working": True}, "working"),
        ({"waiting": True, "working": True}, "waiting"),
        ({"asking": True, "working": True}, "asking"),
        ({"asking": True, "waiting": True}, "asking"),
        ({"safe": True, "waiting": True, "asking": True}, "kept"),
        ({"safe": True, "working": True}, "working"),
        ({"safe": True}, "idle"),
    ],
)
def test_each_row_of_the_states(given: dict[str, bool], state: SessionState) -> None:
    assert session_state(_facts(**given)) == state


def test_every_mix_of_facts_gives_the_first_row_that_holds() -> None:
    names = ("safe", "waiting", "carried", "asking", "working")
    for values in itertools.product((False, True), repeat=len(names)):
        facts = StateFacts(*values)
        rows: list[tuple[bool, SessionState]] = [
            (facts.safe and facts.waiting, "kept"),
            (facts.asking, "asking"),
            (facts.waiting and not facts.carried, "waiting"),
            (facts.working, "working"),
            (True, "idle"),
        ]
        assert session_state(facts) == next(state for holds, state in rows if holds)
