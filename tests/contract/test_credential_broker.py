"""The promises of the credential broker, checked on every adapter of it."""

import asyncio
from collections.abc import Callable

import pytest

from lamplighter.adapters import FakeBroker
from lamplighter.ports import CredentialBroker, Failure, Secret

# Made-up tokens. `notes` has one, and one more a refresh gives. `files` has
# one that no refresh can follow. `calendar` was never signed in.
NOTES = ("made-up-notes-token-1", "made-up-notes-token-2")
FILES = "made-up-files-token-1"


def fake() -> CredentialBroker:
    return FakeBroker({"notes": NOTES, "files": (FILES,)})


BROKERS: dict[str, Callable[[], CredentialBroker]] = {"fake": fake}


@pytest.fixture(params=sorted(BROKERS))
def broker(request: pytest.FixtureRequest) -> CredentialBroker:
    return BROKERS[request.param]()


def value(got: Secret | Failure) -> str:
    assert isinstance(got, Secret), got
    return got.reveal()


def test_a_token_is_given_only_for_its_own_server(broker: CredentialBroker) -> None:
    async def scenario() -> list[Secret | Failure]:
        return [await broker.token(server) for server in ("notes", "files")]

    notes, files = asyncio.run(scenario())
    assert (value(notes), value(files)) == (NOTES[0], FILES)


def test_a_refused_token_is_renewed_into_a_newer_one(broker: CredentialBroker) -> None:
    async def scenario() -> tuple[Secret | Failure, Secret | Failure]:
        first = await broker.token("notes")
        assert isinstance(first, Secret)
        renewed = await broker.renew("notes", first)
        return renewed, await broker.token("notes")

    renewed, after = asyncio.run(scenario())
    assert value(renewed) == NOTES[1]
    assert value(after) == NOTES[1]


def test_a_token_another_caller_renewed_first_gives_the_newer_one(
    broker: CredentialBroker,
) -> None:
    async def scenario() -> tuple[Secret | Failure, Secret | Failure]:
        first = await broker.token("notes")
        assert isinstance(first, Secret)
        one = await broker.renew("notes", first)
        # The second caller was refused the same old token, and must not
        # move past the newer one.
        return one, await broker.renew("notes", first)

    one, two = asyncio.run(scenario())
    assert value(one) == value(two) == NOTES[1]


@pytest.mark.parametrize("server", ["calendar", "files"])
def test_only_a_new_sign_in_can_fix_a_missing_or_spent_token(
    broker: CredentialBroker, server: str
) -> None:
    async def scenario() -> Secret | Failure:
        if server == "calendar":
            return await broker.token(server)
        refused = await broker.token(server)
        assert isinstance(refused, Secret)
        return await broker.renew(server, refused)

    got = asyncio.run(scenario())
    assert isinstance(got, Failure)
    assert (got.kind, got.effect) == ("needs_user", "none")
    assert f"lamplighter connectors sign-in {server}" in got.message
    for token in (*NOTES, FILES):
        assert token not in repr(got)
