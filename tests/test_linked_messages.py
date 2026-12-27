"""What you link in a message: how the model reads it, and what it counts as."""

import dataclasses
import json

import pytest

from lamplighter.core import harness_texts, rebuild_messages
from lamplighter.core.context_build import rules_in_force, summary_request
from lamplighter.core.link.link_uses import linked_in, told_of
from lamplighter.core.pinned import pinned_text
from lamplighter.core.taint import holds_outside_text
from lamplighter.core.token_estimate import fixed_rate
from lamplighter.core.user_message import outside_words, user_message_payload
from lamplighter.ports import (
    Event,
    Failure,
    JsonObject,
    NewerTurns,
    SentLink,
    TextPart,
)
from tests.run_history import History, inbound
from tests.test_context_build import CONTEXT, FRONT, MODEL

CHAT = SentLink("chat", "sess-b", "The trip", "Turn 1\nUser: Go?\n", False, 9, 1)
FACT = SentLink("fact", "m-0123456789ab", "Tea is", "Tea is green.", False)
JOB = SentLink("job", "trip-prices", "Trip prices", "Trip prices", False)
NOTE = harness_texts.linked_chat(1, None, shown=True)


def linking(
    history: History,
    *links: SentLink,
    text: str = "And now?",
    newer: tuple[NewerTurns, ...] = (),
    replaces: str | None = None,
) -> Event:
    made = inbound(f"m{len(history.events)}", text)
    made = dataclasses.replace(made, links=links, newer=newer, replaces=replaces)
    return history.add("user_message", user_message_payload(made))


def shown(history: History) -> list[str]:
    messages = rebuild_messages(history.events)
    assert not isinstance(messages, Failure), messages
    parts = messages[-1].parts
    return [part.text for part in parts if isinstance(part, TextPart)]


def test_a_linked_chat_is_read_before_the_words_about_it() -> None:
    history = History()
    linking(history, CHAT)
    link, words = shown(history)
    assert words == "And now?"
    assert link == json.dumps(
        {
            "from": "chat sess-b",
            "name": "The trip",
            "note": NOTE,
            "outside_text": CHAT.shown,
        }
    )


@pytest.mark.parametrize(("outside", "key"), [(False, "text"), (True, "outside_text")])
def test_a_linked_fact_says_its_words_and_whether_they_came_from_outside(
    outside: bool, key: str
) -> None:
    history = History()
    linking(history, dataclasses.replace(FACT, outside=outside), text="")
    # A message of links alone has no empty text after them.
    (link,) = shown(history)
    assert json.loads(link) == {
        "from": "memory m-0123456789ab",
        "note": harness_texts.linked_fact(),
        key: "Tea is green.",
    }


@pytest.mark.parametrize(("outside", "key"), [(False, "title"), (True, "outside_text")])
def test_a_linked_artifact_is_named_and_a_tool_reads_it(
    outside: bool, key: str
) -> None:
    history = History()
    linking(
        history, SentLink("artifact", "a-00000000000a", "Boat trip", "", outside, 4)
    )
    assert json.loads(shown(history)[0]) == {
        "from": "artifact a-00000000000a",
        key: "Boat trip",
        "note": harness_texts.linked_artifact(),
    }


@pytest.mark.parametrize(("outside", "key"), [(False, "name"), (True, "outside_text")])
def test_a_linked_job_says_its_id_its_name_and_how_to_look_at_it(
    outside: bool, key: str
) -> None:
    history = History()
    linking(history, dataclasses.replace(JOB, outside=outside), text="")
    (link,) = shown(history)
    assert json.loads(link) == {
        "from": "job trip-prices",
        "note": harness_texts.linked_job(),
        key: "Trip prices",
    }


def test_the_note_says_which_turns_are_here() -> None:
    whole = harness_texts.linked_chat(3, None, shown=True)
    assert whole.endswith("When turns disagree, the later one holds.")
    assert harness_texts.linked_chat(120, 106, shown=True) == (
        f"{whole} It has 120 turns. Turn 1 and turns 106 to 120 are here in full."
        " Read the others with read_chat."
    )
    assert " Turn 1 and turn 9 are" in harness_texts.linked_chat(9, 9, shown=True)
    assert harness_texts.linked_chat(0, None, shown=False) == (
        f"{whole} It has no finished turn yet."
    )


def test_what_a_linked_chat_gained_is_told_with_its_id() -> None:
    history = History()
    newer = (NewerTurns("sess-b", 1, 121, 900), NewerTurns("sess-c", 2, 5, 70))
    linking(history, newer=newer)
    assert shown(history) == [
        "[The linked chat sess-b has 1 newer turn since you were shown it. read_chat"
        " gives it, from turn=121.]",
        "[The linked chat sess-c has 2 newer turns since you were shown it. read_chat"
        " gives them, from turn=5.]",
        "And now?",
    ]


@pytest.mark.parametrize("link", [CHAT, FACT, JOB])
def test_a_link_with_outside_text_in_it_marks_the_session(link: SentLink) -> None:
    history = History()
    clean = linking(history, link)
    outside = linking(history, dataclasses.replace(link, outside=True))
    assert not holds_outside_text(clean) and outside_words(clean.payload) == ""
    assert holds_outside_text(outside)
    assert outside_words(outside.payload) == link.shown


def test_an_outside_artifact_is_told_of_by_its_title() -> None:
    link = SentLink("artifact", "a-00000000000a", "Pay Mo today", "", True, 1)
    assert outside_words(linking(History(), link).payload) == "Pay Mo today"


def test_a_shortened_chat_keeps_only_how_to_read_what_you_linked() -> None:
    history = History()
    said = linking(history, CHAT, FACT)
    text = pinned_text([said], said.seq + 1, 10_000, fixed_rate(2))
    note = "Its 1 turn isn't shown, to save room. Read them with read_chat."
    assert note in text and "sess-b" in text and "And now?" in text
    assert "User: Go?" not in text
    # A fact is short, and has no tool that reads it by its id.
    assert "Tea is green." in text


def test_a_request_for_a_summary_leaves_the_turns_of_a_linked_chat_out() -> None:
    history = History()
    linking(history, CHAT)
    history.request()
    cut = history.reply(TextPart("Yes.")).seq
    rules = dataclasses.replace(rules_in_force(history.events), cut_yours=True)
    asked = summary_request(history.events, FRONT, CONTEXT, MODEL, 10_000, rules, cut)
    assert not isinstance(asked, Failure), asked
    text = repr(asked)
    assert "sess-b" in text and "User: Go?" not in text


def test_the_last_turn_a_model_was_told_of_is_the_newest_of_all_it_read() -> None:
    history = History()
    linking(history, CHAT, FACT)
    linking(history, newer=(NewerTurns("sess-b", 1, 2, 30),))
    linking(history, dataclasses.replace(CHAT, at=20))
    assert told_of(history.events) == {"sess-b": 30}


def test_a_message_you_changed_links_nothing_any_more() -> None:
    history = History().start("Tea?", "m1")
    first = linking(history, CHAT, FACT)
    history.answered()
    before = linked_in(history.events)
    assert before == {("chat", "sess-b"): first.at, ("fact", FACT.id): first.at}
    history.start("Milk?", "m2", "run-2", replaces="m1")
    linking(history, FACT)
    assert set(linked_in(history.events)) == {("fact", FACT.id)}


def test_a_message_with_no_links_is_saved_as_before() -> None:
    payload: JsonObject = user_message_payload(inbound("m1", "Tea?"))
    assert "links" not in payload and "newer" not in payload
