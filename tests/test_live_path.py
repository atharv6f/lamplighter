"""The path a session goes on from, once you changed a message you sent earlier."""

import pytest

from lamplighter.core.live_path import Replaceable, live_path, replaceable
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import TextPart, inbound_event_id
from tests.run_history import History, call


def chat(*texts: str) -> History:
    """Give a chat of these messages, each answered by its own text."""
    history = History()
    for number, text in enumerate(texts, start=1):
        history.start(text, f"m{number}", f"run-{number}")
        history.answered(f"Answer to {text}")
    return history


def change(history: History, text: str, native_id: str, of: str) -> None:
    history.start(text, native_id, f"run-{native_id}", replaces=of)
    history.answered(f"Answer to {text}")


def words(history: History) -> list[str]:
    """Give what the path says: your messages, and the replies as you got them."""
    return [
        str(event.payload["text"])
        for event in live_path(history.events)
        if event.type in ("user_message", "reply_ready")
    ]


def seen(history: History) -> RunView:
    view = view_of(history.events)
    assert isinstance(view, RunView), view
    return view


def test_with_no_changed_message_the_path_is_the_whole_log() -> None:
    history = chat("Tea?", "Milk?")
    assert live_path(history.events) == history.events
    assert live_path([]) == []


def test_a_changed_message_takes_the_place_of_all_from_the_one_it_replaces() -> None:
    history = chat("Tea?", "Milk?", "Sugar?")
    change(history, "Oat milk?", "m4", of="m2")
    kept_words = ["Tea?", "Answer to Tea?", "Oat milk?", "Answer to Oat milk?"]
    assert words(history) == kept_words
    kept = [event.seq for event in live_path(history.events)]
    # Each run is seven events, and the session's start comes before the first.
    assert kept == [*range(1, 9), *range(23, 30)]


def test_the_first_message_changed_leaves_the_session_s_own_start() -> None:
    history = chat("Tea?")
    change(history, "Coffee?", "m2", of="m1")
    path = live_path(history.events)
    assert path[0].type == "session_started"
    assert words(history) == ["Coffee?", "Answer to Coffee?"]


def test_a_message_changed_twice_leaves_its_newest_version() -> None:
    history = chat("Tea?", "Milk?")
    change(history, "Oat milk?", "m3", of="m2")
    change(history, "Soy milk?", "m4", of="m3")
    assert words(history)[2:] == ["Soy milk?", "Answer to Soy milk?"]


def test_a_change_before_an_earlier_change_takes_that_one_out_too() -> None:
    history = chat("Tea?", "Milk?")
    change(history, "Oat milk?", "m3", of="m2")
    change(history, "Coffee?", "m4", of="m1")
    assert words(history) == ["Coffee?", "Answer to Coffee?"]


def test_a_memory_index_outlives_the_run_that_saved_it() -> None:
    history = History()
    history.add("session_started", {})
    history.add("memory_snapshot", {"text": "One fact.", "kept_here": False})
    history.start("Tea?", "m1").answered()
    # Private was turned on for the next run only.
    history.add("memory_snapshot", {"text": "A private fact.", "kept_here": True})
    history.start("Milk?", "m2", "run-2", kept_here=True).answered()
    change(history, "Coffee?", "m3", of="m1")
    kept = [e for e in live_path(history.events) if e.type == "memory_snapshot"]
    assert [event.payload["kept_here"] for event in kept] == [False, True]


@pytest.mark.parametrize("of", ["never sent", "m2", "m9"])
def test_a_message_that_replaces_none_on_the_path_is_a_broken_log(of: str) -> None:
    history = chat("Tea?", "Milk?")
    change(history, "Coffee?", "m3", of="m1")
    history.start("Again.", "m9", "run-9", replaces=of)
    with pytest.raises(ValueError, match="live path"):
        live_path(history.events)


def test_the_view_counts_every_run_and_keeps_only_the_words_still_said() -> None:
    history = chat("Tea?", "Milk?")
    history.start("Oat milk?", "m3", "run-3", replaces="m2")
    view = seen(history)
    assert view.run_number == 3
    assert [text for _, text in view.your_words] == ["Tea?", "Oat milk?"]


def test_text_from_outside_in_a_replaced_run_still_marks_the_session() -> None:
    history = History().start("Read the page.", "m1")
    made = call("c1")
    history.step_with(made)
    history.intent(made)
    history.add(
        "tool_result",
        {"call_id": "c1", "text": "A page.", "is_error": False, "tainted": True},
    )
    history.answered()
    history.start("Never mind.", "m2", "run-2", replaces="m1")
    assert seen(history).tainted


def test_the_size_of_a_replaced_request_is_not_the_session_s() -> None:
    history = History().start("Tea?", "m1")
    for estimate in (100, 9_000):
        history.add("model_request", {"deadline_ms": 1, "estimate": estimate})
        history.reply(TextPart("Yes."))
        history.checked()
        history.ready("Yes.")
        history.end()
        if estimate == 100:
            history.start("Read it all.", "m2", "run-2")
    history.start("Read a page.", "m3", "run-3", replaces="m2")
    assert seen(history).session_size == 100


def may_replace(history: History, native_id: str) -> Replaceable | None:
    return replaceable(history.events, inbound_event_id("terminal", native_id))


def test_each_message_that_started_a_run_may_be_replaced() -> None:
    history = chat("Tea?")
    history.start("Milk?", "m2", "run-2", on_this_mac=True)
    first, second = may_replace(history, "m1"), may_replace(history, "m2")
    assert first is not None and second is not None
    assert (first.message.payload["text"], first.on_this_mac) == ("Tea?", False)
    assert (second.message.payload["text"], second.on_this_mac) == ("Milk?", True)
    assert may_replace(history, "never sent") is None


def test_a_message_that_joined_an_open_run_may_not_be_replaced() -> None:
    history = History().start("Tea?", "m1")
    history.said("With milk.", "m2")
    history.answered()
    assert may_replace(history, "m1") is not None
    assert may_replace(history, "m2") is None


def test_a_message_already_replaced_may_not_be_replaced_again() -> None:
    history = chat("Tea?", "Milk?")
    change(history, "Coffee?", "m3", of="m1")
    assert may_replace(history, "m1") is None and may_replace(history, "m2") is None
    assert may_replace(history, "m3") is not None


def test_words_from_outside_may_not_be_replaced() -> None:
    history = History()
    history.start("Tea?", "m1").answered()
    history.run_id = "run-2"
    history.add("run_started", {"trigger": "message", "attempt": 0})
    history.said("A forwarded text.", "m2", outside=True)
    assert may_replace(history, "m2") is None


def test_a_job_s_result_is_never_taken_out_with_a_message_before_it() -> None:
    history = chat("Tea?")
    history.start("The brief.", "m2", "run-2", trigger="job").answered()
    history.start("And why?", "m3", "run-3").answered()
    assert may_replace(history, "m1") is None and may_replace(history, "m2") is None
    assert may_replace(history, "m3") is not None


def test_a_review_s_first_message_is_not_your_own() -> None:
    history = History()
    history.run_id = "run-1"
    asked = {"review": {"pull": 7}}
    history.add("run_started", {"trigger": "message", "attempt": 0, "asked": asked})
    history.said("Look at the change.", "m1")
    assert may_replace(history, "m1") is None
