"""A client you typed for one account is used for another only as you say so."""

import asyncio
from dataclasses import replace
from pathlib import Path

import pytest

from lamplighter.adapters.broker import KnownClient, ServerSignIn
from lamplighter.adapters.broker.item import OAuthItem, bound_values, item_name
from lamplighter.app import connector_commands
from lamplighter.app.connector_commands import folder_servers, sign_in_command
from lamplighter.app.connector_file import mapping_path
from lamplighter.ports import Failure, SignedInAs
from tests.broker_world import HTTP, SIGN_IN, World, oauth_item
from tests.test_connector_commands import Commands
from tests.test_connector_file import HTTP_FILE, limits

JO = SignedInAs("1010", "jo@larkspur.example", company=False)
SAM = SignedInAs("3030", "sam@halyard.example", company=True)
SERVER = ServerSignIn(HTTP, SIGN_IN)
REGISTERED = replace(SIGN_IN, client="dynamic", client_secret=False)


def known(world: World, key_of: str | None, second: ServerSignIn) -> KnownClient | None:
    broker = world.broker({"notes": SERVER, "notes2": second})
    return world.run(broker.known_client("notes2", key_of))


def test_a_second_account_takes_no_client_unasked(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    assert known(world, None, SERVER) is None
    chosen = known(world, "notes", SERVER)
    assert chosen is not None and chosen.client_id == "made-up-client"
    # One it has already is its own, whatever is said.
    world.store_item("notes2", oauth_item(client_id="made-up-client-2"))
    own = known(world, "notes", SERVER)
    assert own is not None and own.client_id == "made-up-client-2"


def test_a_client_of_another_kind_or_place_is_never_taken(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    elsewhere = replace(SIGN_IN, issuer="https://other.example.invalid")
    for sign_in in (REGISTERED, elsewhere):
        assert known(world, "notes", ServerSignIn(HTTP, sign_in)) is None


def signed_in_with_the_key_of_jo(
    commands: Commands, who: SignedInAs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sign `who` in to a second app of the provider, with the client Jo typed."""
    other = HTTP_FILE.replace("[server]\n", '[server]\nservice = "diary"\n', 1)
    other = other.replace('name = "notes"', 'name = "diary"', 1)
    mapping_path(str(commands.own), "notes2").write_text(other)
    servers = folder_servers(str(commands.own), limits(commands.tmp_path)).signed
    parts = commands.parts()
    vars(parts.broker)["_servers"].update(servers)

    def item(server: str, theirs: SignedInAs) -> OAuthItem:
        record = servers[server]
        bound = bound_values(record.sign_in, record.transport)
        return oauth_item(bound=bound, who=theirs)

    async def as_them(*_: object) -> OAuthItem:
        return item("notes2", who)

    saved = asyncio.run(parts.broker.save_sign_in("notes", item("notes", JO)))
    assert not isinstance(saved, Failure), saved
    monkeypatch.setattr(connector_commands, "oauth_sign_in", as_them)
    asyncio.run(sign_in_command("notes2", False, parts, "notes"))


def test_a_key_serves_another_app_of_the_person_who_made_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands = Commands(tmp_path)
    signed_in_with_the_key_of_jo(commands, JO, monkeypatch)
    assert item_name("notes2") in commands.secrets.saved


def test_a_key_does_not_serve_somebody_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands = Commands(tmp_path)
    signed_in_with_the_key_of_jo(commands, SAM, monkeypatch)
    assert commands.said[-1] == (
        "That's sam@halyard.example, and the key is of jo@larkspur.example."
        " Nothing was saved. Sign in with that one, or make a key for this one."
    )
    assert item_name("notes2") not in commands.secrets.saved
