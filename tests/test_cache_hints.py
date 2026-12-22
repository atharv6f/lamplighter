"""Where a request asks the provider to store its start, and for how long."""

import dataclasses
from datetime import datetime, timedelta

import pytest

from lamplighter.core.cache_hints import hints_for, worth_keeping
from lamplighter.ports import CacheHint, Event, KeptFor, utc_text
from tests.run_history import AT, History

SHORT: tuple[KeptFor, KeptFor] = ("five_minutes", "five_minutes")
SHARED = CacheHint("system", 1)
OWN = CacheHint("system", 2)
THIRD = CacheHint("message", 7)
LAST = CacheHint("message", 9)


@pytest.mark.parametrize(
    ("most", "hints"),
    [
        (0, ()),
        (1, (LAST,)),
        (2, (SHARED, LAST)),
        (3, (SHARED, THIRD, LAST)),
        (4, (SHARED, OWN, THIRD, LAST)),
    ],
)
def test_each_row_of_the_hint_table(most: int, hints: tuple[CacheHint, ...]) -> None:
    assert hints_for(most, (2, 3), 10, SHORT) == hints


@pytest.mark.parametrize(
    ("messages", "hints"),
    [
        (0, (SHARED,)),
        (1, (SHARED, CacheHint("message", 0))),
        (2, (SHARED, CacheHint("message", 1))),
        (3, (SHARED, CacheHint("message", 0), CacheHint("message", 2))),
    ],
)
def test_a_request_too_short_for_the_third_hint_has_none(
    messages: int, hints: tuple[CacheHint, ...]
) -> None:
    # And with no text of the session's own, the last system text is marked once.
    assert hints_for(4, (2, 2), messages, SHORT) == hints


def test_no_system_text_gives_no_system_hint() -> None:
    assert hints_for(4, (0, 0), 3, SHORT) == (
        CacheHint("message", 0),
        CacheHint("message", 2),
    )


def test_the_shared_texts_are_kept_apart_from_the_rest() -> None:
    kept = hints_for(4, (2, 3), 10, ("an_hour", "five_minutes"))
    assert [hint.kept_for for hint in kept] == [
        "an_hour",
        "five_minutes",
        "five_minutes",
        "five_minutes",
    ]


def session(*steps: tuple[str, int], channel: str | None = "mac") -> list[Event]:
    """Give events by their type and the second each was saved at."""
    history = History()
    began = datetime.fromisoformat(AT)
    events: list[Event] = []
    for kind, second in steps:
        payload = {"channel": channel} if kind == "user_message" else {}
        at = utc_text(began + timedelta(seconds=second))
        events.append(dataclasses.replace(history.add(kind, payload), at=at))
    return events


SAID, ASKED = "user_message", "model_request"


def test_a_chat_keeps_the_shared_texts_an_hour_and_the_rest_five_minutes() -> None:
    assert worth_keeping(session((SAID, 0))) == ("an_hour", "five_minutes")


def test_a_run_nobody_typed_a_message_for_keeps_everything_five_minutes() -> None:
    job = session((SAID, 0), (ASKED, 1), (SAID, 200), channel=None)
    assert worth_keeping(job) == SHORT


@pytest.mark.parametrize(
    ("waited", "history"),
    [
        (300, "five_minutes"),
        (301, "an_hour"),
        (3_600, "an_hour"),
        # Even an hour would have been too short, so it is not paid for.
        (3_601, "five_minutes"),
    ],
)
def test_the_rest_is_kept_an_hour_from_a_pause_an_hour_would_have_bridged(
    waited: int, history: KeptFor
) -> None:
    # The wait counts from the call's start, which is when its text was
    # stored, to the message the next call answers.
    events = session(
        (SAID, 0), (ASKED, 10), ("model_response", 40), (SAID, 10 + waited)
    )
    assert worth_keeping(events) == ("an_hour", history)


def test_once_a_session_has_paused_its_quick_steps_are_kept_an_hour_too() -> None:
    events = session((SAID, 0), (ASKED, 1), (SAID, 900), (ASKED, 901), (SAID, 910))
    assert worth_keeping(events) == ("an_hour", "an_hour")


def test_calls_close_together_never_add_up_to_a_pause() -> None:
    events = session((SAID, 0), *((ASKED, second) for second in range(0, 1_200, 200)))
    assert worth_keeping(events) == ("an_hour", "five_minutes")
