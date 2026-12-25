"""Whether you have signed in to an account again since a call of it was refused."""

import asyncio
from datetime import datetime

import pytest

from lamplighter.adapters import FakeBroker
from lamplighter.app.chat import Connectors
from lamplighter.app.sign_in_state import sign_in_state

REFUSED_AT = "2026-11-26T07:35:12.345Z"
FIRST = datetime.fromisoformat("2026-11-20T08:00:00.000Z")
JUST_BEFORE = datetime.fromisoformat("2026-11-26T07:35:12.000Z")
AFTER = datetime.fromisoformat("2026-11-26T07:36:00.000Z")


def state(broker: FakeBroker, server: str = "mail") -> str:
    connectors = Connectors(broker=broker, signed_in=frozenset({"mail", "notes"}))
    return asyncio.run(sign_in_state(connectors, server, REFUSED_AT))


@pytest.mark.parametrize(
    ("made_at", "expected"), [(JUST_BEFORE, "needed"), (AFTER, "made")]
)
def test_only_a_sign_in_made_after_the_refusal_counts(
    made_at: datetime, expected: str
) -> None:
    broker = FakeBroker({"mail": ("made-up-1",)}, FIRST)
    assert state(broker) == "needed"
    broker.sign_in("mail", ("made-up-2",), made_at)
    assert state(broker) == expected


def test_an_account_you_signed_out_of_is_still_needed() -> None:
    assert state(FakeBroker({"mail": ("made-up-1",)}), "notes") == "needed"


def test_an_account_you_removed_is_gone() -> None:
    assert state(FakeBroker({"files": ("made-up-1",)}), "files") == "gone"
    nothing_set_up = Connectors()
    assert asyncio.run(sign_in_state(nothing_set_up, "mail", REFUSED_AT)) == "gone"
