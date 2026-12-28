"""A made-up look-up of places, for tests of jobs that send nothing by themselves."""

from lamplighter.app.send_places import Accounts
from lamplighter.ports import JsonValue, SendLine


async def no_places(asked: JsonValue, accounts: Accounts) -> tuple[SendLine, ...]:
    """Find nothing, and fail a test that asks for a place."""
    del accounts
    assert asked == [], "this test asks for no place"
    return ()
