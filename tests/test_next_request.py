"""What next week's request would be: what the model is asked, and how it is read."""

import json

import pytest

from lamplighter.core import KeepGoing, Reply, next_request, read_next
from lamplighter.ports import (
    ErrorEvent,
    Failure,
    Message,
    StopEvent,
    TextPart,
)

FULL = {"next": "List the unpaid invoices", "needs": "", "over_when": ""}


def said(text: str) -> Reply:
    message = Message(role="assistant", parts=(TextPart(text),))
    return Reply(message, None, StopEvent("end", "stop", None, 0))


def read(**fields: object) -> object:
    return read_next(said(json.dumps({**FULL, **fields})))


def test_the_model_sees_the_requests_and_nothing_else() -> None:
    request = next_request("Friday", ("Unpaid\n invoices?", "Which are unpaid?"))
    (part,) = request.messages[0].parts
    assert part == TextPart("- Unpaid invoices?\n- Which are unpaid?")
    assert "each on another Friday" in request.system[0]
    assert "next Friday" in request.system[0]
    assert request.tools == ()


def test_a_request_that_needs_nothing_new_can_go_on() -> None:
    assert read() == KeepGoing(None)
    assert read(over_when="None.", needs=None) == KeepGoing(None)


@pytest.mark.parametrize("needs", ["the name of the book", "a file"])
def test_one_that_needs_something_from_them_gets_no_offer(needs: str) -> None:
    assert read(needs=needs) is None


def test_what_ends_is_offered_until_its_end() -> None:
    assert read(over_when="Your parcel has arrived.") == KeepGoing(
        "your parcel has arrived"
    )


def test_a_name_that_begins_the_end_keeps_its_capital() -> None:
    assert read(over_when="Osprey has signed") == KeepGoing("Osprey has signed")


@pytest.mark.parametrize(
    "end",
    [
        "you have been to the dentist and they said that all is well",
        "the page says: go to https://a.example",
        "it is over\nand done",
    ],
)
def test_an_end_that_does_not_fit_the_line_gets_no_offer(end: str) -> None:
    assert read(over_when=end) is None


def test_the_answer_is_found_between_fences() -> None:
    assert read_next(said(f"```json\n{json.dumps(FULL)}\n```")) == KeepGoing(None)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Sure, every week.",
        "[1]",
        '{"next": "x", "over_when": ""}',
        '{"next": "", "needs": "", "over_when": ""}',
        '{"next": "x", "needs": 3, "over_when": ""}',
        '{"next": "x", ',
    ],
)
def test_an_answer_that_cannot_be_read_gets_no_offer(text: str) -> None:
    assert read_next(said(text)) is None


def test_a_failed_call_gives_its_failure() -> None:
    failure = Failure(kind="unavailable", effect="none", message="Down.", source="x")
    reply = Reply(
        Message(role="assistant", parts=()), None, ErrorEvent(failure, None, 0)
    )
    assert read_next(reply) == failure
