"""Accounts from before are asked whose they are, with the sign-in they have."""

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from lamplighter.adapters.broker import OAuthBroker
from lamplighter.adapters.broker.item import (
    StaticItem,
    bound_values,
    encoded,
    item_name,
)
from lamplighter.app.account_naming import NamingParts, name_accounts
from lamplighter.app.account_rows import account_rows, accounts_by_id
from lamplighter.app.account_who import read_who, write_who
from lamplighter.app.connector_file import MappingFile, mapping_path
from lamplighter.ports import Failure, HttpServer, Secret, SignedInAs, StaticSignIn
from tests.fake_clock import FakeClock
from tests.test_account_who import JO, WORK, Accounts
from tests.test_connector_file import URL, limits

BY_ADDRESS = SignedInAs(None, "jo@larkspur.example", company=False)
type Says = Callable[[MappingFile, Secret], Awaitable[SignedInAs | Failure | None]]


class Before(Accounts):
    """The notes app, signed in to before anyone kept whose sign-in it is."""

    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path)
        self.asked: list[tuple[str, str]] = []
        self.says: SignedInAs | Failure | None = BY_ADDRESS
        self.sign_in_before("notes", None)

    def sign_in_before(
        self, server: str, who: SignedInAs | None, at: str = "2026-11-26T08:00:00.000Z"
    ) -> None:
        bound = bound_values(StaticSignIn("static"), HttpServer("http", URL))
        item = StaticItem(bound, Secret("t", f"token-{server}"), None, at, who)
        value = encoded(server, item)
        assert isinstance(value, Secret)
        self.secrets.saved[item_name(server)] = value

    def named(self, ask: Says | None = None) -> tuple[str, ...]:
        @asynccontextmanager
        async def brokers() -> AsyncGenerator[OAuthBroker]:
            yield self.both().broker

        async def asked(
            mapping: MappingFile, token: Secret
        ) -> SignedInAs | Failure | None:
            self.asked.append((mapping.server, token.reveal()))
            return self.says

        parts = NamingParts(
            str(self.own),
            str(self.store),
            limits(self.tmp_path),
            brokers,
            ask or asked,
            FakeClock(),
        )
        return asyncio.run(name_accounts(parts))

    def who(self, server: str = "notes") -> SignedInAs | None:
        return read_who(str(self.store), server)


def test_an_account_from_before_gets_its_address(tmp_path: Path) -> None:
    before = Before(tmp_path)
    saved = dict(before.secrets.saved)
    assert before.named() == ("notes",)
    assert before.asked == [("notes", "token-notes")]
    assert before.who() == BY_ADDRESS
    assert before.secrets.saved == saved
    rows = account_rows(str(before.own), str(before.store), limits(tmp_path))
    assert not isinstance(rows, str)
    account = accounts_by_id(rows, str(before.store))["notes"]
    assert account.address == "jo@larkspur.example"


def test_an_account_that_is_known_is_not_asked_for(tmp_path: Path) -> None:
    before = Before(tmp_path)
    write_who(str(before.store), "notes", JO)
    assert before.named() == ()
    assert before.asked == []
    assert before.who() == JO


def test_what_the_sign_in_itself_says_is_kept_with_nothing_asked(
    tmp_path: Path,
) -> None:
    before = Before(tmp_path)
    before.sign_in_before("notes", JO)
    assert before.named() == ("notes",)
    assert before.asked == []
    assert before.who() == JO


def test_an_app_that_does_not_say_is_asked_again(tmp_path: Path) -> None:
    before = Before(tmp_path)
    for nothing in (Failure("unavailable", "none", "made up", "t"), None):
        before.says = nothing
        assert before.named() == ()
        assert before.who() is None
    before.says = BY_ADDRESS
    assert before.named() == ("notes",)


def test_one_account_that_fails_does_not_hold_up_another(tmp_path: Path) -> None:
    before = Before(tmp_path)
    before.sign_in_before("notes2", None)

    async def ask(mapping: MappingFile, token: Secret) -> SignedInAs | Failure:
        del token
        if mapping.server == "notes":
            return Failure("unavailable", "none", "made up", "t")
        return WORK

    assert before.named(ask) == ("notes2",)
    assert (before.who("notes"), before.who("notes2")) == (None, WORK)


def test_a_disconnect_or_a_new_sign_in_meanwhile_keeps_nothing(tmp_path: Path) -> None:
    before = Before(tmp_path)

    async def signed_in_anew(mapping: MappingFile, token: Secret) -> SignedInAs:
        del mapping, token
        before.sign_in_before("notes", None, "2026-12-01T08:00:00.000Z")
        return BY_ADDRESS

    async def disconnected(mapping: MappingFile, token: Secret) -> SignedInAs:
        del mapping, token
        mapping_path(str(before.own), "notes").unlink()
        return BY_ADDRESS

    assert before.named(signed_in_anew) == ()
    assert before.who() is None
    assert before.named(disconnected) == ()
    assert before.who() is None


def test_the_same_address_may_sign_in_again_and_gives_its_key(tmp_path: Path) -> None:
    before = Before(tmp_path)
    before.named()
    assert before.signs_in("notes", WORK) == 1
    assert before.who() == BY_ADDRESS
    assert before.signs_in("notes2", JO) == 1
    assert Accounts.held_by(before, "notes2") is None
    assert before.signs_in("notes", JO) == 0
    assert before.who() == JO
