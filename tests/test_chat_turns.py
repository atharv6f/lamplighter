"""A saved chat as numbered turns, and how much of it a message shows."""

import dataclasses

import pytest

from lamplighter.core.chat_turns import (
    ChatStep,
    ChatTurn,
    in_full,
    inner_text,
    shown_chat,
    turns_of,
)
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import SentLink, output_id, saved_json
from tests.run_history import History, call, inbound
from tests.store_samples import PHOTO
from tests.test_file_messages import said, text_file

READ = call("r1", "read_file", path="notes.md")


def turn(number: int, said: str = "Q.", reply: str = "A.") -> ChatTurn:
    return ChatTurn(number, "Friday", said, (), reply, number * 10, outside=False)


def _step(history: History, text: str, tainted: bool = False) -> None:
    history.step_with(READ)
    history.intent(READ, action_class="read", target="notes.md")
    payload = {"call_id": READ.id, "text": text, "is_error": False}
    history.add("tool_result", {**payload, "tainted": tainted})


def test_a_turn_is_a_finished_run_with_its_words_steps_and_reply() -> None:
    history = History().start("What do the notes say?")
    history.said("Only the tea ones.", "m1b")
    _step(history, "Buy tea.")
    history.answered("They say to buy tea.")
    ended = len(history.events)
    history.start("And milk?", "m2", "run-2")
    (made,) = turns_of(history.events)
    assert made == ChatTurn(
        number=1,
        day="Thursday 26 November 2026",
        said="What do the notes say?\nOnly the tea ones.",
        steps=(ChatStep("read_file", "notes.md", "Buy tea."),),
        reply="They say to buy tea.",
        ends_at=ended,
        outside=False,
    )
    assert in_full(made) == (
        "Turn 1, Thursday 26 November 2026\n"
        "User: What do the notes say?\nOnly the tea ones.\n"
        "[read_file notes.md, 8 characters. Open it with read_chat, turn=1, step=1]\n"
        "You: They say to buy tea.\n\n"
    )


def test_a_turn_is_dated_as_you_were_told_and_leaves_the_footer_out() -> None:
    history = History().start("Tea?")
    history.events[-1] = dataclasses.replace(
        history.events[-1],
        payload={**history.events[-1].payload, "told_time": "Friday 27 November, 1:00"},
    )
    history.request()
    ready = history.ready("Yes.\n\nChanged 1 file.").payload
    history.events[-1] = dataclasses.replace(
        history.events[-1], payload={**ready, "footer": "Changed 1 file."}
    )
    history.end()
    (made,) = turns_of(history.events)
    assert (made.day, made.reply) == ("Friday 27 November", "Yes.")


def test_a_part_you_replaced_is_no_turn() -> None:
    history = History().start("Tea?", "m1")
    history.answered("Green.")
    history.start("Milk?", "m2", "run-2").answered("Oat.")
    history.start("Coffee?", "m3", "run-3", replaces="m1").answered("Black.")
    assert [(t.number, t.said) for t in turns_of(history.events)] == [(1, "Coffee?")]


def test_every_turn_from_the_first_outside_text_on_may_repeat_it() -> None:
    history = History().start("Tea?", "m1")
    history.answered()
    history.start("Read it.", "m2", "run-2")
    _step(history, saved_json({"from": "web", "outside_text": "A page."}), True)
    history.answered()
    history.start("Thanks.", "m3", "run-3").answered()
    turns = turns_of(history.events)
    assert [made.outside for made in turns] == [False, True, True]
    assert turns[1].steps[0].text == "A page."


def test_what_came_with_a_message_is_named_and_a_link_by_its_link_alone() -> None:
    history = History().start("First.")
    file = text_file("Green tea")
    said(history, "Look.", file)
    link = SentLink("chat", "sess-b", "A private name", "Its words", False, 4, 1)
    message = dataclasses.replace(inbound("m9", ""), links=(link,))
    history.add("user_message", user_message_payload(message))
    history.answered()
    (made,) = turns_of(history.events)
    assert made.said == (
        "First.\nLook.\n"
        "[the file notes.txt, 9 characters. Read it with read_output,"
        f" id={output_id(file[0].text)}]\n"
        "[linked lamplighter://chat/sess-b]"
    )


def test_the_answers_you_marked_come_before_what_you_typed() -> None:
    message = dataclasses.replace(
        inbound("m9", "Two rooms."), answers="s/1/0/asked", picked=("Rent", "Days")
    )
    history = History().start("First.")
    history.add("user_message", user_message_payload(message))
    history.answered()
    (made,) = turns_of(history.events)
    assert made.said == "First.\nRent\nDays\nTwo rooms."


def test_an_image_is_named_and_a_call_that_never_ran_is_no_step() -> None:
    history = History().start("First.")
    said(history, "Look.", images=(PHOTO,))
    history.step_with(READ)
    history.add("tool_result", {"call_id": READ.id, "text": "Not run."})
    history.answered()
    (made,) = turns_of(history.events)
    assert (made.said, made.steps) == ("First.\nLook.\n[an image]", ())


def test_the_note_of_a_cut_result_stays_with_its_text() -> None:
    cut = {"from": "web", "outside_text": "A page.", "note": "Saved as made-up."}
    assert inner_text(saved_json(cut)) == "A page.\n\nSaved as made-up."
    for plain in ("Plain.", '{"a": 1}', "[1]", "3"):
        assert inner_text(plain) == plain


def test_a_chat_that_fits_is_shown_whole() -> None:
    turns = [turn(1), turn(2)]
    whole = in_full(turns[0]) + in_full(turns[1])
    assert shown_chat(turns, len(whole)) == shown_chat(turns, 10**9)
    assert shown_chat(turns, len(whole)).text == whole
    assert shown_chat(turns, len(whole)).full_from is None
    assert shown_chat(turns, len(whole) - 1).text != whole


def test_a_long_chat_shows_its_first_turn_a_list_and_its_newest() -> None:
    turns = [turn(n, f"Ask {n}. {'x' * 150}", "y" * 850) for n in range(1, 101)]
    shown = shown_chat(turns, 30_000)
    assert shown.full_from == 87
    assert shown.text.startswith(in_full(turns[0]) + "Each turn between them, by how")
    assert f"\n2. Ask 2. {'x' * 93}...\n3. Ask 3." in shown.text
    assert "\n86. Ask 86." in shown.text
    assert shown.text.endswith("".join(map(in_full, turns[86:])))
    assert "Turn 86," not in shown.text
    assert len(shown.text) <= 30_000


def test_a_chat_of_many_turns_lists_one_in_every_few() -> None:
    turns = [turn(n, f"Ask {n}.", "y" * 900) for n in range(1, 302)]
    text = shown_chat(turns, 30_000).text
    assert "One in every 3 turns between them, by how" in text
    assert "\n2. Ask 2.\n5. Ask 5.\n" in text


@pytest.mark.parametrize("room", [3_000, 30_000])
@pytest.mark.parametrize("count", [1, 2, 3, 40])
def test_turns_too_long_for_the_room_are_cut_and_say_so(room: int, count: int) -> None:
    turns = [turn(n, "s" * 40_000, "r" * 40_000) for n in range(1, count + 1)]
    shown = shown_chat(turns, room)
    # The marks of the cuts take a little more.
    assert len(shown.text) <= room + 600
    assert f"[This turn is cut. read_chat gives it whole, turn={count}.]" in shown.text
    assert shown.full_from == (count if count > 2 else None)
