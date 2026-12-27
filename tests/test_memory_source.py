"""Where a memory came from, read from a made-up log of its session."""

import dataclasses
from typing import Any

from lamplighter.core import outside_text, source_lines
from lamplighter.ports import Event, MemoryItem
from tests.memory_kit import by_command, item
from tests.run_history import History, call

QUOTE = "my dentist is now Dr Ahn"


def log_with(*outside: str) -> tuple[History, list[Event]]:
    """A session where you said the quote, then tools read each outside text."""
    history = History("s-7c1e").start(f"By the way {QUOTE}.")
    results: list[Event] = []
    for n, text in enumerate(outside):
        made = call(f"call_{n}", "web_fetch", url="https://example.invalid/")
        history.step_with(made)
        intent = history.intent(made)
        result = history.result(made, text)
        tainted = dataclasses.replace(
            result, payload={**result.payload, "tainted": True}, cause=intent.event_id
        )
        history.events[-1] = tainted
        results.append(tainted)
    return history, results


def made_at(reply_seq: int, **fields: Any) -> MemoryItem:
    source: dict[str, Any] = {
        "session_id": "s-7c1e",
        "reply_seq": reply_seq,
        "quote": QUOTE,
    }
    return item("m-0000000000ab", "Sam's dentist is Dr Ahn.", **{**source, **fields})


def test_the_message_that_holds_the_quote_is_said() -> None:
    history, _ = log_with()
    lines = source_lines(made_at(len(history.events) + 1), history.events)
    assert lines == (f"Said: By the way {QUOTE}.",)


def test_a_message_from_outside_this_mac_is_never_your_words() -> None:
    history = History("s-7c1e").start("Hello.")
    history.add("user_message", {"text": f"Forwarded: {QUOTE}.", "outside": True})
    lines = source_lines(made_at(len(history.events) + 1), history.events)
    assert lines == ("Said: no message of theirs before the call holds the quote.",)


def test_an_answer_you_only_pressed_is_never_your_words() -> None:
    history = History("s-7c1e").start("Hello.")
    pressed = {"text": f"{QUOTE}.", "outside": False, "answers": "s/1/0/asked"}
    history.add("user_message", pressed)
    lines = source_lines(made_at(len(history.events) + 1), history.events)
    assert lines == ("Said: no message of theirs before the call holds the quote.",)


def test_a_message_about_a_fact_from_outside_gives_the_fact_s_words() -> None:
    about = {"kind": "fact", "id": "m-0000000000cd", "words": "Pay the made-up bill."}
    history = History("s-7c1e").start("Hello.")
    said = {"text": f"And {QUOTE}.", "outside": False}
    history.add("user_message", {**said, "about": {**about, "outside": True}})
    fact = made_at(len(history.events) + 1, tainted=True)
    assert outside_text(fact, history.events) == "Pay the made-up bill."
    # What you typed beside them is still yours.
    assert source_lines(fact, history.events)[0] == f"Said: And {QUOTE}."


def test_a_forwarded_message_about_a_fact_from_outside_gives_both() -> None:
    about = {
        "kind": "fact",
        "id": "m-0000000000cd",
        "words": "Pay it.",
        "outside": True,
    }
    history = History("s-7c1e").start("Hello.")
    forwarded = {"text": "A forwarded note.", "outside": True, "about": about}
    history.add("user_message", forwarded)
    fact = made_at(len(history.events) + 1, tainted=True)
    assert outside_text(fact, history.events) == "A forwarded note.\nPay it."


def test_a_tainted_item_names_the_newest_outside_text_before_its_reply() -> None:
    long = "x" * 400
    history, results = log_with("The first page.", long, "After the reply.")
    reply_seq = results[2].seq - 1
    fact = made_at(reply_seq, tainted=True)
    lines = source_lines(fact, history.events)
    assert lines[1] == "Outside text before it: the result of web_fetch: " + "x" * 300


def test_an_item_with_no_quote_or_no_call_says_so() -> None:
    history, _ = log_with()
    no_quote = made_at(len(history.events) + 1, quote=None)
    assert source_lines(no_quote, history.events) == ("Said: no quote was given.",)
    assert source_lines(by_command("m-0000000000cc", "Sam."), history.events) == ()


def test_a_run_that_started_with_sets_loaded_names_them_as_its_outside_text() -> None:
    history = History("s-7c1e").start(f"By the way {QUOTE}.")
    started = next(e for e in history.events if e.type == "run_started")
    place = history.events.index(started)
    history.events[place] = dataclasses.replace(
        started, payload={**started.payload, "preloaded_sets": ["notes"]}
    )
    fact = made_at(len(history.events) + 1, tainted=True)
    lines = source_lines(fact, history.events)
    assert lines[1] == "Outside text before it: run_started: the sets notes"


def test_the_outside_text_before_a_tainted_item_is_given_whole() -> None:
    long = "y" * 400
    history, results = log_with("The first page.", long, "After the reply.")
    reply_seq = results[2].seq - 1
    assert outside_text(made_at(reply_seq, tainted=True), history.events) == long


def test_only_a_tainted_item_from_a_call_has_outside_text() -> None:
    history, results = log_with("The first page.")
    after = results[0].seq + 1
    assert outside_text(made_at(after), history.events) is None
    command = by_command("m-0000000000cc", "Sam.", tainted=True)
    assert outside_text(command, history.events) is None
    clean_log, _ = log_with()
    end = len(clean_log.events) + 1
    assert outside_text(made_at(end, tainted=True), clean_log.events) == ""
