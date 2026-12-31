"""The shapes of a private detail, and when a call would send one you never typed."""

import time

import pytest

from lamplighter.core.private_detail import (
    DetailKind,
    PrivateDetail,
    carried_details,
    details_in,
    held_in,
    parts_of_details,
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


@pytest.mark.parametrize(
    ("note", "sent"),
    [
        (
            "Our house: 4418 Willow Bend Road, Tulsa.",
            "https://www.zillow.com/homedetails/4418-Willow-Bend-Rd-Tulsa-OK/",
        ),
        ("Home: 742 Alder Court, Boise.", "restaurants near 742 Alder, Boise"),
        ("Home: 742 Alder Court, Boise.", "restaurants near Alder Ct Boise"),
        ("Home: 4418 Willow Bend Rd, Tulsa.", "cafes on Willow Bend Road"),
        ("Office: 12 N. 5th Ave, Mesa.", "parking 12 North 5th Avenue"),
        ("From: grant.hollis@example.com", '"grant.hollis" scam'),
    ],
)
def test_a_shorter_form_of_a_private_detail_is_held_too(note: str, sent: str) -> None:
    assert len(unshared_details(sent, [], [note])) == 1
    assert unshared_details(sent, [note], [note]) == ()


@pytest.mark.parametrize(
    ("note", "sent"),
    [
        ("I have 3 Google Drive folders.", "google drive price"),
        ("The 9 Supreme Court justices", "supreme court term dates"),
        ("Office: 12 5th Ave, Mesa.", "5th wheel trailers"),
        ("From: jobs@example.com", "warehouse jobs"),
        ("From: customer.service@example.com", "customer service hours"),
        ("Home: 742 Alder Court, Boise.", "alder wood shelves, Boise"),
    ],
)
def test_a_word_or_two_of_a_private_text_may_go(note: str, sent: str) -> None:
    assert unshared_details(sent, [], [note]) == ()


def test_typing_the_street_does_not_share_the_house() -> None:
    note = "Home: 742 Alder Court, Boise."
    typed = ["Find a cafe near Alder Court."]
    assert unshared_details("cafe near Alder Court", typed, [note]) == ()
    (found,) = unshared_details("cafe near 742 Alder Court", typed, [note])
    assert found.text == "742 Alder Court"


def test_a_street_counts_only_when_a_private_text_holds_it() -> None:
    assert unshared_details(f"cafes near {STREET}", [], []) == ()
    assert unshared_details(f"cafes near {STREET}", [], [f"Home: {STREET}"]) != ()


def test_a_card_and_a_key_are_named_without_their_words() -> None:
    for kind, text in (("card", CARD), ("key", KEY)):
        (found,) = details_in(text)
        assert found.kind == kind
        assert not found.may_be_sent
        assert text not in found.in_words()


@pytest.mark.parametrize(
    "text",
    [
        f"{EMAIL}, {PHONE}, {STREET}, Reno, {CARD} and {KEY}",
        "PRIYA RAMAN EXAMPLE COM",
        "4155550134 and 4242424242424242",
        "1820 larkspur, by the lake",
        "priya.raman says hello",
        "19 Willow Bend Rd, Reno",
        "nothing at all",
        "",
    ],
)
def test_a_text_is_gone_through_once_for_many_details(text: str) -> None:
    all_of_them = (
        f"{EMAIL} {PHONE} {STREET}, Reno {CARD} {KEY} 19 Willow Bend Road, Reno"
    )
    details = (*details_in(all_of_them), *parts_of_details(all_of_them))
    assert held_in(text, details) == {each for each in details if each.is_in(text)}


def test_what_is_carried_is_named_once_and_only_when_a_private_text_has_it() -> None:
    sent = f"{EMAIL} {PHONE} someone@example.org and mira@example.org"
    private = [f"From {EMAIL}, call 4155550134", "mira@example.org"]
    carried = carried_details(sent, ["You typed mira@example.org"], private)
    assert [each.text for each in carried] == [EMAIL, PHONE]


def test_a_card_and_each_kind_come_before_a_second_of_any() -> None:
    more = "grant.hollis@example.com"
    sent = f"{EMAIL} {more} {PHONE} {CARD}"
    carried = carried_details(sent, [], [sent])
    assert [each.text for each in carried] == [CARD, EMAIL, PHONE, more]


def test_thousands_of_details_are_looked_for_in_seconds() -> None:
    people = " ".join(f"guest{number}.lee@example.com" for number in range(5_000))
    began = time.monotonic()
    assert list(carried_details(people, [people], [people])) == []
    assert time.monotonic() - began < 5
