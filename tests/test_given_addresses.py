"""An address you may be handed comes from you or the web, and never by a detour."""

from dataclasses import replace

import pytest

from lamplighter.core.given_addresses import is_given, texts_that_give
from lamplighter.ports import JsonObject, JsonValue
from tests.run_history import History, call

PAY = "https://pay.example/bill/7"
SAVED: JsonObject = {"sha256": "a" * 64, "size": 9_000, "media_type": "text/plain"}
SAVED_ID = f"{'a' * 32}-{'a' * 32}-9000"


def web(
    history: History,
    name: str,
    sent: str,
    text: str,
    number: int = 1,
    **more: JsonValue,
) -> None:
    """Save one call with what it was sent, and its result."""
    made = call(f"c{number}", name, sent=sent)
    history.step_with(made)
    intent = history.intent(made, "read", sent)
    result = history.result(made, text)
    history.events[-1] = replace(
        result, payload={**result.payload, **more}, cause=intent.event_id
    )


def page(address: str, text: str) -> str:
    return f"URL: {address}\nStatus: 200\nType: text/html\n\n{text}"


def may_open(history: History) -> bool:
    return is_given(PAY, texts_that_give(history.events))


def test_an_address_you_typed_is_given_and_one_you_pressed_is_not() -> None:
    assert may_open(History().start(f"Pay {PAY}"))
    pressed = History().start("Pay it.")
    more = {"text": PAY, "outside": False, "answers": "s/1/0/asked"}
    pressed.add("user_message", more)
    assert not may_open(pressed)


def test_what_a_search_found_is_given_but_not_the_words_it_was_sent() -> None:
    found = History().start("Pay the bill.")
    web(found, "web_search", "bill", f"Results for: bill\n\n1. Bill\n   URL: {PAY}")
    assert may_open(found)
    echoed = History().start("Pay the bill.")
    web(echoed, "web_search", PAY, f"Results for: {PAY}\n\nNo results.")
    assert not may_open(echoed)


def test_a_page_counts_only_when_its_own_address_was_given() -> None:
    linked = page("https://shop.example/", f"Pay at {PAY}")
    typed = History().start("Look at https://shop.example/")
    web(typed, "web_fetch", "https://shop.example/", linked)
    assert may_open(typed)
    # The model had this address from a mail or a file, or made it up.
    steered = History().start("Pay the bill.")
    web(steered, "web_fetch", "https://shop.example/", linked)
    assert not may_open(steered)
    itself = History().start("Pay the bill.")
    web(itself, "web_fetch", PAY, page(PAY, "Pay here."))
    assert not may_open(itself)


def test_where_a_page_sent_the_fetch_on_to_is_not_given() -> None:
    # The first lines name the page the site ended on.
    moved = History().start("Look at https://shop.example/")
    web(moved, "web_fetch", "https://shop.example/", page(PAY, "Moved."))
    assert not may_open(moved)


def test_a_failed_call_and_a_helpers_report_give_nothing() -> None:
    failed = History().start("Pay the bill.")
    web(failed, "web_search", "bill", f"\nNo such page: {PAY}", is_error=True)
    assert not may_open(failed)
    reported = History().start("Pay the bill.")
    web(reported, "read_pages", "bill", f"It is\n\n{PAY}")
    assert not may_open(reported)


@pytest.mark.parametrize(
    ("typed", "given"), [("Look at https://shop.example/", True), ("Pay.", False)]
)
def test_more_of_a_page_counts_as_the_page_does(typed: str, given: bool) -> None:
    history = History().start(typed)
    start = page("https://shop.example/", "A long page.")
    web(history, "web_fetch", "https://shop.example/", start, full_output=SAVED)
    web(history, "read_output", SAVED_ID, f"[Characters 9 to 99.]\n{PAY} now", 2)
    assert may_open(history) == given


def test_an_address_cut_by_the_end_of_a_part_is_none() -> None:
    history = History().start("Look at https://shop.example/")
    start = page("https://shop.example/", "A long page.")
    web(history, "web_fetch", "https://shop.example/", start, full_output=SAVED)
    web(history, "read_output", SAVED_ID, f"[Characters 9 to 99.]\n{PAY}", 2)
    assert not may_open(history)


def test_more_of_a_search_gives_nothing_since_it_repeats_the_query() -> None:
    history = History().start("Pay the bill.")
    shown = f"Results for: {PAY}\n\nMany results."
    web(history, "web_search", PAY, shown, full_output=SAVED)
    web(history, "read_output", SAVED_ID, f"[Characters 0 to 99.]\n{shown}", 2)
    assert not may_open(history)


@pytest.mark.parametrize(
    ("source", "given"),
    [
        (f"It is {PAY}.", True),
        (f"({PAY})", True),
        (f"{PAY}/ is it", True),
        ("pay.example/bill/7", True),
        # The address goes on, or is cut short.
        (f"{PAY}?to=me", False),
        (f"{PAY}#to", False),
        (f"{PAY}/again", False),
        (f"{PAY}...", False),
        (f"{PAY}…", False),
    ],
)
def test_the_address_must_stand_whole(source: str, given: bool) -> None:
    assert is_given(PAY, (source,)) == given


@pytest.mark.parametrize(
    ("address", "source", "given"),
    [
        # A name that may be a file's counts only with its `https://`.
        ("https://notes.md", "Fix notes.md please", False),
        ("https://report.zip/", "Read report.zip", False),
        ("https://notes.md", "Open https://notes.md", True),
        ("https://www.shop.example", "Open www.shop.example", True),
    ],
)
def test_a_file_you_name_is_no_site(address: str, source: str, given: bool) -> None:
    assert is_given(address, (source,)) == given
