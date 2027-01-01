"""The order in which the service's worker takes up ready sessions."""

import dataclasses

from lamplighter.core.worker_queue import (
    ANSWERED,
    CHAT,
    GAVE_WAY,
    JOB,
    OTHER,
    UNDO,
    Place,
    ReadySessions,
    place_of,
)
from lamplighter.ports import Inbound
from tests.run_history import inbound

EARLY = "2026-03-01T08:00:00.000Z"
LATER = "2026-03-01T08:05:00.000Z"
LATEST = "2026-03-01T08:10:00.000Z"


def row(channel: str, at: str, native_id: str = "n1") -> Inbound:
    return dataclasses.replace(
        inbound(native_id), channel=channel, sent_at=at, received_at=at
    )


def places(table: dict[str, Place]) -> ReadySessions:
    ready = ReadySessions()
    for session_id in table:
        ready.mark_ready(session_id, EARLY)
    return ready


def order(ready: ReadySessions, table: dict[str, Place]) -> list[str]:
    picked: list[str] = []
    while (found := ready.next_session(lambda sid, _at: table[sid])) is not None:
        picked.append(found)
        ready.drop(found)
    return picked


# Where a session stands.


def test_a_message_from_a_chat_puts_its_session_first() -> None:
    assert place_of([row("telegram", LATER)], None, EARLY) == Place(CHAT, LATER)
    assert place_of([row("terminal", LATER)], None, EARLY) == Place(CHAT, LATER)
    assert place_of([row("mac", LATER)], None, EARLY) == Place(CHAT, LATER)


def test_an_answer_of_yours_puts_its_session_before_every_run() -> None:
    answer = dataclasses.replace(row("mac", LATER, "n2"), kind="approval_answer")
    place = place_of([row("jobs", EARLY), answer], LATEST, EARLY)
    assert place == Place(ANSWERED, LATER)
    assert Place(UNDO, LATEST) < place < Place(GAVE_WAY, EARLY)


def test_a_jobs_session_you_replied_to_goes_with_the_chats() -> None:
    assert place_of([row("telegram", LATER)], LATEST, EARLY) == Place(CHAT, LATER)


def test_a_jobs_session_goes_by_its_due_time() -> None:
    assert place_of([row("jobs", LATER)], LATEST, EARLY) == Place(JOB, LATEST)
    assert place_of([], LATEST, EARLY) == Place(JOB, LATEST)


def test_any_other_session_goes_by_its_oldest_row_or_when_it_was_ready() -> None:
    assert place_of([row("jobs", LATER)], None, EARLY) == Place(OTHER, LATER)
    assert place_of([], None, EARLY) == Place(OTHER, EARLY)


def test_only_the_oldest_row_says_where_a_session_stands() -> None:
    rows = [row("jobs", EARLY, "n1"), row("telegram", LATER, "n2")]
    assert place_of(rows, None, EARLY) == Place(OTHER, EARLY)


# The order.


def test_chats_go_first_then_the_rest_then_jobs_each_oldest_first() -> None:
    table = {
        "job-late": Place(JOB, LATEST),
        "job-early": Place(JOB, EARLY),
        "other": Place(OTHER, EARLY),
        "chat-late": Place(CHAT, LATER),
        "chat-early": Place(CHAT, EARLY),
    }
    assert order(places(table), table) == [
        "chat-early",
        "chat-late",
        "other",
        "job-early",
        "job-late",
    ]


def test_a_tie_goes_to_the_lesser_session_id_whatever_order_they_came_in() -> None:
    table = {"sess-c": Place(CHAT, EARLY), "sess-a": Place(CHAT, EARLY)}
    ready = ReadySessions()
    for session_id in ("sess-c", "sess-b", "sess-a"):
        ready.mark_ready(session_id, EARLY)
    table["sess-b"] = Place(CHAT, EARLY)
    assert order(ready, table) == ["sess-a", "sess-b", "sess-c"]


def test_the_place_is_asked_with_the_time_the_session_first_became_ready() -> None:
    ready = ReadySessions()
    ready.mark_ready("sess-a", EARLY)
    ready.mark_ready("sess-a", LATEST)
    asked: list[str] = []

    def place(session_id: str, ready_at: str) -> Place:
        asked.append(ready_at)
        return Place(OTHER, ready_at)

    assert ready.next_session(place) == "sess-a"
    assert asked == [EARLY]


def test_nothing_ready_gives_none() -> None:
    assert ReadySessions().next_session(lambda _sid, at: Place(OTHER, at)) is None


def test_a_session_passed_over_is_not_given_and_stays_ready() -> None:
    ready = ReadySessions()
    ready.mark_ready("sess-a", EARLY)
    ready.mark_ready("sess-b", LATER)

    def place(_sid: str, at: str) -> Place:
        return Place(OTHER, at)

    assert ready.next_session(place, lambda sid: sid == "sess-a") == "sess-b"
    assert ready.next_session(place, lambda _sid: True) is None
    assert ready.is_ready("sess-a")
    assert ready.next_session(place) == "sess-a"


# Parked sessions.


def test_a_parked_session_is_not_picked_until_its_time() -> None:
    ready = ReadySessions()
    ready.mark_ready("sess-a", EARLY)
    ready.park("sess-a", LATER)
    assert not ready.is_ready("sess-a")
    assert ready.next_session(lambda _sid, at: Place(OTHER, at)) is None
    assert ready.wake_parked(EARLY) == ()
    assert ready.parked == {"sess-a": LATER}
    assert ready.wake_parked(LATER) == ("sess-a",)
    assert ready.is_ready("sess-a")
    assert ready.parked == {}


def test_a_message_for_a_parked_session_makes_it_ready_at_once() -> None:
    ready = ReadySessions()
    ready.park("sess-a", LATEST)
    ready.mark_ready("sess-a", EARLY)
    assert ready.is_ready("sess-a")
    assert ready.parked == {}
    assert ready.wake_parked(LATEST) == ()


def test_parking_a_ready_session_takes_it_out_of_the_ready_set() -> None:
    ready = ReadySessions()
    ready.mark_ready("sess-a", EARLY)
    ready.park("sess-a", LATER)
    ready.mark_ready("sess-b", EARLY)
    assert ready.next_session(lambda _sid, at: Place(OTHER, at)) == "sess-b"


def test_woken_sessions_come_in_session_order() -> None:
    ready = ReadySessions()
    ready.park("sess-b", EARLY)
    ready.park("sess-a", EARLY)
    ready.park("sess-c", LATEST)
    assert ready.wake_parked(LATER) == ("sess-a", "sess-b")


def test_the_working_session_is_noted_and_cleared() -> None:
    ready = ReadySessions()
    assert ready.working is None
    ready.begin("sess-a")
    assert ready.working == "sess-a"
    ready.end()
    assert ready.working is None


def test_each_begin_and_end_is_told_after_the_change() -> None:
    seen: list[str | None] = []
    ready = ReadySessions(lambda: seen.append(ready.working))
    ready.begin("sess-a")
    ready.end()
    assert seen == ["sess-a", None]


def test_the_line_has_the_carried_session_first_then_the_last_pick_s_order() -> None:
    table = {
        "sess-a": Place(OTHER, LATER),
        "sess-b": Place(CHAT, LATEST),
        "sess-c": Place(JOB, EARLY),
    }
    ready = places(table)
    assert ready.ahead() == {}
    picked = ready.next_session(lambda sid, _at: table[sid])
    assert picked == "sess-b"
    # Until the worker begins the pick, no session has a worker.
    assert ready.ahead() == {}
    ready.begin("sess-b")
    assert ready.ahead() == {"sess-b": 0, "sess-a": 1, "sess-c": 2}
    ready.end()
    ready.drop("sess-b")
    assert ready.ahead() == {}


def test_the_line_holds_only_ready_sessions_the_last_pick_placed() -> None:
    table = {
        "sess-a": Place(OTHER, LATER),
        "sess-b": Place(OTHER, LATEST),
        "sess-c": Place(CHAT, EARLY),
        "sess-d": Place(CHAT, EARLY),
    }
    ready = ReadySessions()
    for session_id in ("sess-a", "sess-b", "sess-c"):
        ready.mark_ready(session_id, EARLY)
    picked = ready.next_session(
        lambda sid, _at: table[sid], lambda sid: sid == "sess-c"
    )
    assert picked == "sess-a"
    ready.begin("sess-a")
    # One the other lane carries, one parked since, and one made ready
    # since the pick are not in this line.
    ready.park("sess-b", LATEST)
    ready.mark_ready("sess-d", EARLY)
    assert ready.ahead() == {"sess-a": 0}


def test_a_session_parked_until_none_wakes_only_when_marked_ready() -> None:
    ready = ReadySessions()
    ready.park("sess-a", None)
    assert ready.wake_parked("9999-12-31T23:59:59.999Z") == ()
    assert ready.parked == {"sess-a": None}
    ready.mark_ready("sess-a", LATER)
    assert ready.is_ready("sess-a")
    assert ready.parked == {}
