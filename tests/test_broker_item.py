"""The Keychain item of a sign-in: its round trip, its rules and its bindings."""

import base64
import json
import random
from dataclasses import replace

import pytest

from lamplighter.adapters.broker.item import (
    MOST_ITEM_CHARACTERS,
    OAuthItem,
    StaticItem,
    binding_refusal,
    bound_values,
    decoded,
    encoded,
    fingerprint,
    typed_item,
)
from lamplighter.ports import Secret, StaticSignIn, utc_text
from tests.broker_world import HTTP, LOCAL, SIGN_IN, oauth_item, static_item
from tests.fake_clock import START

HEX = set("0123456789abcdef")


def plain(item: OAuthItem | StaticItem) -> dict[str, object]:
    value = encoded("notes", item)
    assert isinstance(value, Secret)
    text = value.reveal()
    return json.loads(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)))


def same(one: OAuthItem | StaticItem, two: object) -> bool:
    """Say whether two items hold the same values, secrets by their value."""
    assert type(two) is type(one)
    for name in one.__slots__:
        left, right = getattr(one, name), getattr(two, name)
        if isinstance(left, Secret):
            assert isinstance(right, Secret) and right.reveal() == left.reveal()
        else:
            assert left == right, name
    return True


@pytest.mark.parametrize(
    "item",
    [
        oauth_item(),
        oauth_item(
            access_token=Secret("connector_notes_access", "made-up-access"),
            access_expires_at="2026-11-26T08:35:12.345Z",
            refresh_expires_at="2027-05-26T07:35:12.345Z",
            client_secret=None,
        ),
        static_item(),
        static_item("2027-01-31"),
    ],
    ids=["oauth", "oauth with every field", "static", "static with its day"],
)
def test_an_item_reads_back_as_it_was_saved(item: OAuthItem | StaticItem) -> None:
    value = encoded("notes", item)
    assert isinstance(value, Secret) and value.name == "connector_notes"
    assert set(value.reveal()) <= set(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    )
    assert same(item, decoded("notes", value))


def test_an_item_leaves_out_what_it_does_not_hold() -> None:
    assert set(plain(oauth_item())) == {
        "v",
        "kind",
        "bound",
        "client_id",
        "client_secret",
        "refresh_token",
        "scopes",
        "signed_in_at",
    }
    assert set(plain(static_item())) == {"v", "kind", "bound", "token", "signed_in_at"}


def test_an_item_over_the_limit_is_refused_with_its_size() -> None:
    def item_of(length: int) -> OAuthItem:
        return oauth_item(client_id="m" * length)

    empty = encoded("notes", item_of(0))
    assert isinstance(empty, Secret)
    base = len(empty.reveal())
    # Three bytes of JSON make four characters of base64url.
    fits = (MOST_ITEM_CHARACTERS - base) * 3 // 4
    assert isinstance(encoded("notes", item_of(fits)), Secret)
    over = encoded("notes", item_of(fits + 3))
    assert isinstance(over, str)
    assert over.startswith("The sign-in of notes would be ")
    assert over.endswith(" characters in the Keychain, over the 4000 it can hold.")


def test_an_item_is_never_all_hex() -> None:
    chooser = random.Random(7)
    for _ in range(1_000):
        length = chooser.randint(1, 40)
        token = "".join(chooser.choice("0123456789abcdef") for _ in range(length))
        value = encoded("notes", oauth_item(client_id=token))
        assert isinstance(value, Secret)
        assert not set(value.reveal()) <= HEX


def saved_as(table: dict[str, object]) -> Secret:
    text = json.dumps(table).encode()
    return Secret(
        "connector_notes", base64.urlsafe_b64encode(text).decode().rstrip("=")
    )


@pytest.mark.parametrize(
    "change",
    [
        {"v": 2},
        {"kind": "password"},
        {"extra": 1},
        {"bound": {"url": 1}},
        {"bound": []},
        {"refresh_token": ""},
        {"refresh_token": 7},
        {"scopes": "notes.read"},
        {"scopes": ["notes.read", ""]},
        {"signed_in_at": "2026-11-26T07:35:12"},
        {"signed_in_at": "yesterday"},
        {"access_token": "made-up-access"},
        {"access_expires_at": "2026-11-26T08:35:12.345Z"},
    ],
    ids=lambda change: next(iter(change)) + "=" + repr(next(iter(change.values()))),
)
def test_a_damaged_oauth_item_is_not_read(change: dict[str, object]) -> None:
    table = {**plain(oauth_item()), **change}
    got = decoded("notes", saved_as(table))
    assert got == (
        "The saved sign-in of notes cannot be read. Sign in again:"
        " lamplighter connectors sign-in notes."
    )


@pytest.mark.parametrize(
    "change",
    [
        {"token": ""},
        {"expires_on": "2027-1-31"},
        {"expires_on": "31 January"},
        {"client_id": "x"},
    ],
)
def test_a_damaged_static_item_is_not_read(change: dict[str, object]) -> None:
    got = decoded("notes", saved_as({**plain(static_item()), **change}))
    assert isinstance(got, str)


@pytest.mark.parametrize("text", ["", "!!!!", "e", "eyJub3Q", "bm90IGpzb24", "W10"])
def test_a_value_that_is_not_an_item_says_nothing_of_itself(text: str) -> None:
    got = decoded("notes", Secret("connector_notes", text))
    assert isinstance(got, str) and "cannot be read" in got
    if len(text) > 3:
        assert text not in got


def test_json_nested_too_deep_to_read_is_not_an_item() -> None:
    deep = base64.urlsafe_b64encode(b"[" * 100_000).decode("ascii")
    got = decoded("notes", Secret("connector_notes", deep))
    assert isinstance(got, str) and "cannot be read" in got


def test_each_bound_value_must_be_the_file_s_own() -> None:
    item = oauth_item()
    bound = bound_values(SIGN_IN, HTTP)
    assert bound == {
        "issuer": SIGN_IN.issuer,
        "token_endpoint": SIGN_IN.token_endpoint,
        "resource": SIGN_IN.resource,
        "revocation_endpoint": SIGN_IN.revocation_endpoint,
        "url": HTTP.url,
    }
    assert binding_refusal("notes", item, bound) is None
    assert (
        bound_values(replace(SIGN_IN, revocation_endpoint=None), HTTP)[
            "revocation_endpoint"
        ]
        == ""
    )
    assert binding_refusal(
        "notes", item, {**bound, "revocation_endpoint": "https://x.invalid/"}
    ) == (
        "The saved sign-in of notes was made for another revocation endpoint. Sign"
        " in again: lamplighter connectors sign-in notes."
    )
    for key in bound:
        moved = {**bound, key: "https://elsewhere.invalid/"}
        assert binding_refusal("notes", item, moved) is not None, key
    assert binding_refusal("notes", item, {**bound, "command_sha256": "b" * 64}) == (
        "The saved sign-in of notes was made for another program. Sign in again:"
        " lamplighter connectors sign-in notes."
    )


def test_a_static_token_is_bound_to_its_program_or_its_address() -> None:
    static = StaticSignIn("static", False)
    assert bound_values(static, LOCAL) == {"command_sha256": LOCAL.command_sha256}
    assert bound_values(static, HTTP) == {"url": HTTP.url}
    item = static_item()
    moved = replace(LOCAL, command_sha256="b" * 64)
    assert binding_refusal("files", item, bound_values(static, moved)) == (
        "The saved sign-in of files was made for another program. Sign in again:"
        " lamplighter connectors sign-in files."
    )


def test_a_typed_token_is_checked_and_keeps_a_day_only_when_it_has_one() -> None:
    record = (StaticSignIn("static", False), HTTP)
    longest = Secret("t", "x" * 1_000)
    item = typed_item("files", record, longest, "2026-12-31", START)
    assert isinstance(item, StaticItem) and item.expires_on is None
    assert item.bound == {"url": HTTP.url} and item.signed_in_at == utc_text(START)
    too_long = typed_item("files", record, Secret("t", "x" * 1_001), None, START)
    assert too_long == (
        "The token for files must be 1 to 1,000 printable ASCII characters, with"
        " no space."
    )
    dated = (StaticSignIn("static", True), HTTP)
    kept = typed_item("files", dated, longest, "2026-12-31", START)
    assert isinstance(kept, StaticItem) and kept.expires_on == "2026-12-31"


def test_a_fingerprint_tells_two_values_apart_and_shows_neither() -> None:
    one = Secret("a", "made-up-one")
    assert fingerprint(one) == fingerprint(Secret("b", "made-up-one"))
    assert fingerprint(one) != fingerprint(Secret("a", "made-up-two"))
    assert "made-up" not in fingerprint(one) and len(fingerprint(one)) == 64
