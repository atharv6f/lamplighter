"""A message typed with a job or a fact open, as the model is told of it."""

import dataclasses
from zoneinfo import ZoneInfo

import pytest

from lamplighter.core.taint import holds_outside_text
from lamplighter.core.user_message import about_of, shown_text, user_message_payload
from lamplighter.ports import USER_MESSAGE, AboutThing, JsonObject
from lamplighter.ports.inbox_check import check_accept
from tests.run_history import History, inbound, stop

JOB = AboutThing("job", "morning-notes")
FACT = AboutThing("fact", "m-0123456789ab", "The person prefers window seats.")
HELD = dataclasses.replace(FACT, outside=True)


def payload_of(about: AboutThing | None) -> JsonObject:
    said = dataclasses.replace(inbound("n1", "Change it."), about=about)
    return user_message_payload(said)


@pytest.mark.parametrize(
    ("about", "line"),
    [
        (
            JOB,
            "[Written with the job morning-notes open: it is about that job, unless"
            " it says otherwise. look_at_jobs gives its setup and its results.]",
        ),
        (
            FACT,
            "[Written with the saved memory m-0123456789ab open: it is about that"
            " memory, unless it says otherwise. The memory says: The person prefers"
            " window seats.]",
        ),
    ],
)
def test_the_model_reads_what_was_open_over_your_message(
    about: AboutThing, line: str
) -> None:
    assert shown_text(payload_of(about)) == f"{line}\nChange it."


def test_the_time_comes_before_what_was_open() -> None:
    said = dataclasses.replace(
        inbound("n1", "Change it."), about=JOB, sent_at="2026-12-24T23:05:00.000Z"
    )
    shown = shown_text(user_message_payload(said, ZoneInfo("Europe/Lisbon")))
    first, second, last = shown.split("\n")
    assert first == "[Thursday 24 December 2026, 23:05, Europe/Lisbon]"
    assert second.startswith("[Written with the job ") and last == "Change it."


def test_a_message_with_nothing_open_is_saved_and_shown_as_before() -> None:
    payload = payload_of(None)
    assert "about" not in payload
    assert about_of(payload) is None
    assert shown_text(payload) == "Change it."


def test_a_fact_from_outside_is_shown_as_outside_text_and_marks_the_chat() -> None:
    payload = payload_of(HELD)
    wrapped = (
        '{"from": "memory m-0123456789ab",'
        ' "outside_text": "The person prefers window seats."}'
    )
    assert f"The memory says: {wrapped}]" in shown_text(payload)
    history = History()
    assert holds_outside_text(history.add(USER_MESSAGE, payload))
    assert not holds_outside_text(history.add(USER_MESSAGE, payload_of(FACT)))


def test_only_a_message_is_about_something() -> None:
    assert (
        check_accept(dataclasses.replace(inbound("n1"), about=JOB), 9_000, "t") is None
    )
    unfit = dataclasses.replace(stop("n1"), about=JOB)
    assert check_accept(unfit, 9_000, "t") is not None
    no_id = dataclasses.replace(inbound("n1"), about=AboutThing("job", ""))
    assert check_accept(no_id, 9_000, "t") is not None


def test_what_older_or_newer_code_saved_is_still_read() -> None:
    saved: JsonObject = {"kind": "job", "id": "notes"}
    assert about_of({"about": saved}) == AboutThing("job", "notes")
    newer: JsonObject = {**saved, "words": None, "outside": False, "colour": "blue"}
    assert about_of({"about": newer}) == AboutThing("job", "notes")
