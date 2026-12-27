"""A sign-in is saved only for the account it is of, and one person connects once."""

import asyncio
from dataclasses import replace
from pathlib import Path

import pytest

from lamplighter.adapters.broker.item import (
    StaticItem,
    bound_values,
    decoded,
    encoded,
    item_name,
)
from lamplighter.adapters.github_account import TokenOwner
from lamplighter.app.account_rows import account_rows, rows_path, write_rows
from lamplighter.app.account_who import read_who, who_path, write_who
from lamplighter.app.connector_approval import copy_path
from lamplighter.app.connector_commands import (
    ConnectorParts,
    folder_servers,
    sign_in_command,
)
from lamplighter.app.connector_file import mapping_path
from lamplighter.ports import (
    Failure,
    HttpServer,
    Secret,
    SignedInAs,
    StaticSignIn,
)
from tests.test_connector_commands import STATIC_FILE, TYPED, Commands
from tests.test_connector_file import URL, limits

JO = SignedInAs("1010", "jo@larkspur.example", company=False)
WORK = SignedInAs("2020", "jo@halyard.example", company=True)
SAME_APP = STATIC_FILE.replace("[server]\n", '[server]\nservice = "notes"\n', 1)


class Accounts(Commands):
    """Two accounts of the notes app, each with a typed token."""

    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path, SAME_APP)
        mapping_path(str(self.own), "notes2").write_text(SAME_APP)
        self.notes.token = TYPED

    def both(self) -> ConnectorParts:
        parts = self.parts()
        servers = folder_servers(str(self.own), limits(self.tmp_path)).signed
        vars(parts.broker)["_servers"].update(servers)
        return parts

    def signs_in(self, server: str, who: SignedInAs, key_of: str | None = None) -> int:
        self.owner = TokenOwner(who, None)
        return asyncio.run(sign_in_command(server, False, self.both(), key_of))

    def held_by(self, server: str) -> SignedInAs | None:
        value = self.secrets.saved.get(item_name(server))
        if value is None:
            return None
        item = decoded(server, value)
        assert isinstance(item, StaticItem)
        return item.who


def test_signing_in_again_as_someone_else_changes_nothing(tmp_path: Path) -> None:
    accounts = Accounts(tmp_path)
    assert accounts.signs_in("notes", JO) == 0
    before = dict(accounts.secrets.saved)
    assert accounts.signs_in("notes", WORK) == 1
    assert accounts.said[-1] == (
        "That's jo@halyard.example. This account is jo@larkspur.example."
        " Nothing was saved."
    )
    assert accounts.secrets.saved == before
    assert read_who(str(accounts.store), "notes") == JO


def test_the_same_person_may_sign_in_again_under_a_new_address(tmp_path: Path) -> None:
    accounts = Accounts(tmp_path)
    assert accounts.signs_in("notes", JO) == 0
    moved = replace(JO, shown="jo.lark@larkspur.example")
    assert accounts.signs_in("notes", moved) == 0
    assert accounts.held_by("notes") == moved
    assert read_who(str(accounts.store), "notes") == moved


def test_a_sign_out_does_not_forget_whose_account_it_was(tmp_path: Path) -> None:
    accounts = Accounts(tmp_path)
    assert accounts.signs_in("notes", JO) == 0
    accounts.secrets.saved.pop(item_name("notes"))
    assert accounts.signs_in("notes", WORK) == 1
    assert accounts.signs_in("notes", JO) == 0


def test_one_person_is_connected_once_to_an_app(tmp_path: Path) -> None:
    accounts = Accounts(tmp_path)
    assert accounts.signs_in("notes", JO) == 0
    assert accounts.signs_in("notes2", JO) == 1
    assert accounts.said[-1] == (
        "jo@larkspur.example is connected already. Nothing was saved."
    )
    assert accounts.held_by("notes2") is None
    assert accounts.signs_in("notes2", WORK) == 0


def test_one_person_may_be_connected_to_two_apps(tmp_path: Path) -> None:
    accounts = Accounts(tmp_path)
    other = SAME_APP.replace('service = "notes"', 'service = "files"').replace(
        'name = "notes"', 'name = "files"'
    )
    mapping_path(str(accounts.own), "notes2").write_text(other)
    assert accounts.signs_in("notes", JO) == 0
    assert accounts.signs_in("notes2", JO) == 0


def test_a_sign_in_from_before_takes_nobody(tmp_path: Path) -> None:
    accounts = Accounts(tmp_path)
    old = StaticItem(
        bound_values(StaticSignIn("static"), HttpServer("http", URL)),
        Secret("t", "made-up-old"),
        None,
        "2026-11-26T08:00:00.000Z",
    )
    value = encoded("notes", old)
    assert isinstance(value, Secret)
    accounts.secrets.saved[item_name("notes")] = value
    assert accounts.signs_in("notes", JO) == 1
    assert accounts.said[-1] == (
        "It isn't known whose account this was, so nothing was saved."
        " Disconnect it, then connect it again."
    )
    assert accounts.secrets.saved[item_name("notes")] == value


def test_an_account_disconnected_meanwhile_gets_no_sign_in(tmp_path: Path) -> None:
    accounts = Accounts(tmp_path)
    parts = accounts.both()

    async def gone(transport: object, token: Secret) -> TokenOwner:
        del transport, token
        mapping_path(str(accounts.own), "notes").unlink()
        return TokenOwner(JO, None)

    parts = replace(parts, token_owner=gone)
    assert asyncio.run(sign_in_command("notes", False, parts)) == 1
    assert accounts.said[-1] == (
        "notes was disconnected meanwhile, so nothing was saved."
    )
    assert accounts.secrets.saved == {}


def test_two_sign_ins_at_once_cannot_both_be_one_person(tmp_path: Path) -> None:
    accounts = Accounts(tmp_path)
    accounts.owner = TokenOwner(JO, None)

    async def scenario() -> tuple[int, int]:
        return await asyncio.gather(
            sign_in_command("notes", False, accounts.both()),
            sign_in_command("notes2", False, accounts.both()),
        )

    assert sorted(asyncio.run(scenario())) == [0, 1]
    assert len(accounts.secrets.saved) == 1


def test_a_token_whose_owner_is_not_told_is_not_saved(tmp_path: Path) -> None:
    accounts = Accounts(tmp_path)
    accounts.owner = Failure("unavailable", "none", "GitHub answered 500.", "t")
    assert asyncio.run(sign_in_command("notes", False, accounts.both())) == 1
    assert accounts.said[-1] == "GitHub answered 500. Nothing was saved."
    assert accounts.secrets.saved == {}


@pytest.mark.parametrize("saved", [None, b"{", b"\xff", b'{"key": "1"}'])
def test_a_copy_that_does_not_read_says_nobody(
    tmp_path: Path, saved: bytes | None
) -> None:
    write_who(str(tmp_path), "notes", JO)
    assert read_who(str(tmp_path), "notes") == JO
    path = who_path(str(tmp_path), "notes")
    path.unlink() if saved is None else path.write_bytes(saved)
    assert read_who(str(tmp_path), "notes") is None


def test_with_the_list_of_accounts_unread_nobody_is_signed_in(tmp_path: Path) -> None:
    accounts = Accounts(tmp_path)
    parts = accounts.both()
    rows_path(str(accounts.store)).parent.mkdir(parents=True, exist_ok=True)
    rows_path(str(accounts.store)).write_text("not a list of accounts")
    accounts.owner = TokenOwner(JO, None)
    assert asyncio.run(sign_in_command("notes", False, parts)) == 1
    assert accounts.said[-1].endswith(" Nothing was saved.")
    assert accounts.secrets.saved == {}


def test_an_account_you_disconnected_does_not_hold_its_person(tmp_path: Path) -> None:
    accounts = Accounts(tmp_path)
    assert accounts.signs_in("notes", JO) == 0
    rows = account_rows(
        str(accounts.own), str(accounts.store), limits(accounts.tmp_path)
    )
    assert not isinstance(rows, str), rows
    # A kill between the row and the file leaves a file that counts for nothing.
    write_rows(
        str(accounts.store),
        [replace(row, removed=True) if row.id == "notes" else row for row in rows],
    )
    assert accounts.signs_in("notes2", JO) == 0
    assert accounts.signs_in("notes", WORK) == 1
    assert accounts.said[-1] == (
        "notes was disconnected meanwhile, so nothing was saved."
    )


def test_a_sign_in_made_for_another_address_still_belongs_to_somebody(
    tmp_path: Path,
) -> None:
    accounts = Accounts(tmp_path)
    assert accounts.signs_in("notes", JO) == 0
    who_path(str(accounts.store), "notes").unlink()
    moved = SAME_APP.replace("https://mcp.example.invalid", "https://new.invalid")
    accounts.write(moved)
    before = dict(accounts.secrets.saved)
    assert accounts.signs_in("notes", WORK) == 1
    assert accounts.said[-1].startswith("It isn't known whose account this was")
    assert accounts.secrets.saved == before


def test_an_account_you_approved_and_know_nobody_of_takes_nobody(
    tmp_path: Path,
) -> None:
    accounts = Accounts(tmp_path)
    copy = copy_path(str(accounts.store), "notes")
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_bytes(b"an approved copy")
    assert accounts.signs_in("notes", JO) == 1
    assert accounts.secrets.saved == {}


def test_a_person_is_not_connected_beside_an_account_that_cannot_be_read(
    tmp_path: Path,
) -> None:
    accounts = Accounts(tmp_path)
    assert accounts.signs_in("notes", JO) == 0
    who_path(str(accounts.store), "notes").unlink()
    accounts.secrets.unreadable = {item_name("notes")}
    accounts.secrets.failing_kind = "unavailable"
    assert accounts.signs_in("notes2", JO) == 1
    assert "could not be read" in accounts.said[-1]


def test_a_server_of_your_own_gets_no_sign_in_once_it_is_gone(tmp_path: Path) -> None:
    accounts = Accounts(tmp_path)
    parts = accounts.both()

    async def gone(transport: object, token: Secret) -> None:
        del transport, token
        mapping_path(str(accounts.own), "notes").unlink()

    parts = replace(parts, token_owner=gone)
    assert asyncio.run(sign_in_command("notes", False, parts)) == 1
    assert accounts.secrets.saved == {}
