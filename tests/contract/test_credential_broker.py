"""The promises of the credential broker, checked on every adapter of it.

`notes` is signed in, and its sign-in renews. `files` is signed in, and a
renewal of its token is turned down. `calendar` was never signed in.
"""

import asyncio
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from lamplighter.adapters import FakeBroker
from lamplighter.adapters.broker import ServerSignIn
from lamplighter.adapters.broker.item import bound_values
from lamplighter.ports import (
    CredentialBroker,
    Failure,
    FreshnessReport,
    HttpServer,
    Secret,
    utc_text,
)
from tests.broker_world import HTTP, SIGN_IN, World, oauth_item
from tests.contract.owner_part import parts_for
from tests.fake_clock import START

FILES = HttpServer("http", "https://files.example.invalid/mcp")
FILES_SIGN_IN = replace(SIGN_IN, resource=FILES.url)
CALENDAR = HttpServer("http", "https://calendar.example.invalid/mcp")
# Every made-up token either adapter may hold.
MADE_UP = ("made-up-notes", "made-up-files", "made-up-access", "made-up-refresh")


def fake(tmp_path: Path) -> CredentialBroker:
    return FakeBroker(
        {
            "notes": ("made-up-notes-token-1", "made-up-notes-token-2"),
            "files": ("made-up-files-token-1",),
        }
    )


def oauth(tmp_path: Path) -> CredentialBroker:
    world = World(tmp_path, oauth_item())
    world.store_item(
        "files",
        oauth_item(
            bound=bound_values(FILES_SIGN_IN, FILES),
            refresh_token=Secret("connector_files_refresh", "made-up-files-refresh"),
            access_token=Secret("connector_files_access", "made-up-files-access"),
            access_expires_at=utc_text(START + timedelta(hours=1)),
        ),
    )
    world.endpoint.turned_down = {"made-up-files-refresh"}
    return world.broker(
        {
            "notes": ServerSignIn(HTTP, SIGN_IN),
            "files": ServerSignIn(FILES, FILES_SIGN_IN),
            "calendar": ServerSignIn(CALENDAR, replace(SIGN_IN, resource=CALENDAR.url)),
        }
    )


BROKERS: dict[str, Callable[[Path], CredentialBroker]] = parts_for(
    "CredentialBroker",
    {"fake": fake, "oauth": oauth},
)


@pytest.fixture(params=sorted(BROKERS))
def broker(request: pytest.FixtureRequest, tmp_path: Path) -> CredentialBroker:
    return BROKERS[request.param](tmp_path)


def value(got: Secret | Failure) -> str:
    assert isinstance(got, Secret), got
    return got.reveal()


def test_a_token_is_given_only_for_its_own_server(broker: CredentialBroker) -> None:
    async def scenario() -> list[Secret | Failure]:
        return [await broker.token(server) for server in ("notes", "files")]

    notes, files = asyncio.run(scenario())
    assert value(notes) != value(files)


def test_a_refused_token_is_renewed_into_a_newer_one(broker: CredentialBroker) -> None:
    async def scenario() -> tuple[Secret, Secret | Failure, Secret | Failure]:
        first = await broker.token("notes")
        assert isinstance(first, Secret)
        renewed = await broker.renew("notes", first)
        return first, renewed, await broker.token("notes")

    first, renewed, after = asyncio.run(scenario())
    assert value(renewed) != first.reveal()
    assert value(after) == value(renewed)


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
    assert value(one) == value(two)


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
    for piece in MADE_UP:
        assert piece not in repr(got)


def test_a_signed_in_server_holds_and_one_never_signed_in_needs_you(
    broker: CredentialBroker,
) -> None:
    async def scenario() -> list[FreshnessReport]:
        until = START + timedelta(minutes=30)
        return [
            await broker.ensure_fresh(name, until) for name in ("notes", "calendar")
        ]

    notes, calendar = asyncio.run(scenario())
    assert notes.state in ("fresh", "refreshed", "expires_soon")
    assert calendar.state == "needs_user"
    assert "lamplighter connectors sign-in calendar" in calendar.message


def test_the_time_of_a_sign_in_stands_through_a_renewal_and_a_refusal(
    broker: CredentialBroker,
) -> None:
    async def scenario() -> list[datetime | Failure]:
        times: list[datetime | Failure] = []
        # `notes` renews its token, and the renewal for `files` is refused.
        for server in ("notes", "files"):
            times.append(await broker.signed_in_at(server))
            token = await broker.token(server)
            assert isinstance(token, Secret)
            await broker.renew(server, token)
            times.append(await broker.signed_in_at(server))
        return times

    notes, notes_after, files, files_after = asyncio.run(scenario())
    assert isinstance(notes, datetime) and notes.tzinfo is not None
    assert isinstance(files, datetime) and files.tzinfo is not None
    assert (notes_after, files_after) == (notes, files)


def test_a_server_never_signed_in_to_has_no_time_of_a_sign_in(
    broker: CredentialBroker,
) -> None:
    got = asyncio.run(broker.signed_in_at("calendar"))
    assert isinstance(got, Failure) and got.kind == "needs_user"
