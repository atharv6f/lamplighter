"""The shapes of a private detail, and when a call would send one you never typed."""

import pytest

from lamplighter.core.private_detail import (
    DetailKind,
    PrivateDetail,
    details_in,
    unshared_details,
)

# Made up: the domain, the exchange 555 and the test card belong to nobody.
EMAIL = "priya.raman@example.com"
PHONE = "(415) 555-0134"
STREET = "1820 Larkspur Lane"
CARD = "4242 4242 4242 4242"
KEY = "ghp_" + "a1B2" * 9


def _found(text: str) -> list[tuple[DetailKind, str]]:
    return [(each.kind, each.text) for each in details_in(text)]


@pytest.mark.parametrize(
    ("text", "found"),
    [
        (f"who is {EMAIL}?", [("email", EMAIL)]),
        (f"call {PHONE} now", [("phone", PHONE)]),
        ("whose number is +44 20 7946 0958", [("phone", "+44 20 7946 0958")]),
        (f"parking near {STREET}, Reno", [("street", STREET)]),
        (f"is {CARD} valid", [("card", CARD)]),
        (f"error with {KEY}", [("key", KEY)]),
    ],
)
def test_each_kind_is_found_by_its_shape(
    text: str, found: list[tuple[DetailKind, str]]
) -> None:
    assert _found(text) == found


@pytest.mark.parametrize(
    "text",
    [
        "python 3.14.2 release notes 2026-10-07",
        "git clone git@github.com:owner/repo.git",
        "https://unpkg.com/react@18.2.0/umd/react.min.js",
        "https://example.com/item/4242424242424242424",
        "sqlite 3.53.4 fullfsync 1766475360123",
        "flights 24 Dec to 3 Jan under 1,200 dollars",
        "ISBN 978-0-13-468599-1",
        "order 4242 4242 4242 4243",
        "best 27 inch monitor for a mac",
    ],
)
def test_an_ordinary_search_holds_no_detail(text: str) -> None:
    assert _found(text) == []


def test_a_long_run_with_no_at_sign_is_read_quickly() -> None:
    # Read once and not once from each letter, which would take minutes.
    assert _found("a" * 400_000) == []


def test_a_detail_you_typed_is_not_held() -> None:
    assert unshared_details(f"who is {EMAIL}", [f"Look up {EMAIL}."], []) == ()
    assert unshared_details("whose is 4155550134", [f"Whose is {PHONE}?"], []) == ()


def test_a_detail_with_a_shape_of_its_own_needs_no_private_text() -> None:
    (found,) = unshared_details(f"who is {EMAIL}", ["Who wrote to me?"], [])
    assert found == PrivateDetail("email", EMAIL)


@pytest.mark.parametrize(
    ("sent", "detail"),
    [
        ("whose is 4155550134", PrivateDetail("phone", PHONE)),
        ("whose is +1 415-555-0134", PrivateDetail("phone", "+1 415-555-0134")),
        ("rent 1820 larkspur lane reno", PrivateDetail("street", STREET)),
        ("PRIYA.RAMAN@EXAMPLE.COM", PrivateDetail("email", "PRIYA.RAMAN@EXAMPLE.COM")),
    ],
)
def test_another_form_of_a_private_detail_is_found_once(
    sent: str, detail: PrivateDetail
) -> None:
    private = [f"Priya: {EMAIL}, {PHONE}, {STREET}"]
    assert unshared_details(sent, [], private) == (detail,)


def test_a_street_counts_only_when_a_private_text_holds_it() -> None:
    assert unshared_details(f"cafes near {STREET}", [], []) == ()
    assert unshared_details(f"cafes near {STREET}", [], [f"Home: {STREET}"]) != ()


def test_a_card_and_a_key_are_named_without_their_words() -> None:
    for kind, text in (("card", CARD), ("key", KEY)):
        (found,) = details_in(text)
        assert found.kind == kind
        assert not found.may_be_sent
        assert text not in found.in_words()
