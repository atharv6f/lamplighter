"""Images in your messages: how they are saved, and how the model is shown them."""

import dataclasses
from typing import Any, cast

from lamplighter.core import harness_texts, rebuild_messages
from lamplighter.core.pinned import pinned_images, pinned_text
from lamplighter.core.session_images import images_of
from lamplighter.core.taint import holds_outside_text
from lamplighter.core.token_estimate import fixed_rate
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import (
    BlobHandle,
    Failure,
    ImagePart,
    JsonObject,
    Part,
    TextPart,
    image_squares,
)
from tests.run_history import History, inbound

NOTE = TextPart(harness_texts.IMAGE_WORDS_NOTE)
FIXED = fixed_rate(2)


def image(name: str, width: int = 280, height: int = 140) -> ImagePart:
    return ImagePart(BlobHandle(name * 64, 1_000, "image/png"), width, height)


def label(number: int, width: int = 280, height: int = 140) -> TextPart:
    return TextPart(f"[Image {number}, {width} by {height} pixels]")


def said(
    history: History, text: str, *images: ImagePart, outside: bool = False
) -> None:
    native_id = f"m{len(history.events)}"
    made = dataclasses.replace(inbound(native_id, text), images=images, outside=outside)
    history.add("user_message", user_message_payload(made))


def ended_run(history: History, text: str, *images: ImagePart) -> None:
    history.add("run_started", {})
    said(history, text, *images)
    history.request()
    history.reply(TextPart("Done."))
    history.end()


def user_parts(history: History) -> list[tuple[Part, ...]]:
    messages = rebuild_messages(history.events)
    assert not isinstance(messages, Failure), messages
    return [message.parts for message in messages if message.role == "user"]


def test_a_message_keeps_its_images_and_one_without_names_none() -> None:
    a, b = image("a"), image("b")
    made = dataclasses.replace(inbound("m1"), images=(a, b))
    assert images_of(user_message_payload(made)) == (a, b)
    plain = user_message_payload(inbound("m1"))
    assert "images" not in plain and images_of(plain) == ()


def test_each_image_follows_its_label_and_the_words_come_last() -> None:
    history = History()
    a, b = image("a"), image("b", 560, 420)
    said(history, "Which is older?", a, b)
    asked = TextPart("Which is older?")
    assert user_parts(history) == [(label(1), a, label(2, 560, 420), b, NOTE, asked)]


def test_images_are_numbered_through_the_whole_session() -> None:
    history = History()
    a, b, c = image("a"), image("b"), image("c")
    ended_run(history, "First.", a, b)
    ended_run(history, "No image here.")
    ended_run(history, "Third.", c)
    first, _, third = user_parts(history)
    assert first[2] == label(2)
    assert third == (label(3), c, NOTE, TextPart("Third."))


def test_a_message_of_an_image_alone_has_no_empty_text() -> None:
    history = History()
    a = image("a")
    said(history, "", a)
    assert user_parts(history) == [(label(1), a, NOTE)]


def test_words_forwarded_with_an_image_stay_marked_as_not_yours() -> None:
    history = History()
    said(history, "", image("a"), outside=True)
    (parts,) = user_parts(history)
    last = parts[-1]
    assert isinstance(last, TextPart) and harness_texts.FORWARDED_NOTE in last.text


def test_a_saved_image_that_does_not_fit_is_a_failure() -> None:
    history = History()
    bad: list[object] = [{"width": 1}, "an image"]
    for images in ([bad[0]], [bad[1]], "no list"):
        payload = {**user_message_payload(inbound("m1")), "images": images}
        history.events.clear()
        history.add("user_message", cast(JsonObject, payload))
        found = rebuild_messages(history.events)
        assert isinstance(found, Failure) and found.kind == "fatal"


def test_an_image_marks_the_session_since_its_words_may_be_anyones() -> None:
    history = History()
    said(history, "Hello.")
    said(history, "Hello.", image("a"))
    assert [holds_outside_text(event) for event in history.events] == [False, True]


def pinned(history: History, most: int) -> tuple[Any, ...]:
    return pinned_images(history.events, len(history.events) + 1, most, FIXED)


def test_after_a_summary_the_newest_images_are_shown_again_while_they_fit() -> None:
    history = History()
    a, b = image("a"), image("b")
    ended_run(history, "x" * 20, a)
    ended_run(history, "y" * 20, b)
    # At two bytes a token each text is 10 tokens, and each image its own
    # squares and half its label's bytes.
    each = image_squares(280, 140) + len(label(1).text) // 2
    assert pinned(history, 20 + 2 * each) == (label(1), a, label(2), b)
    assert pinned(history, 20 + 2 * each - 1) == (label(2), b)
    assert pinned(history, 20 + each - 1) == ()
    # Labels stay with the words either way.
    text = pinned_text(history.events, len(history.events) + 1, 20, FIXED)
    assert f"<user_message>{label(1).text}\n{'x' * 20}</user_message>" in text
    assert f"<user_message>{label(2).text}\n{'y' * 20}</user_message>" in text


def test_all_the_images_of_one_message_are_shown_again_or_none() -> None:
    history = History()
    ended_run(history, "x" * 20, image("a"), image("b"))
    each = image_squares(280, 140) + len(label(1).text) // 2
    assert pinned(history, 10 + 2 * each - 1) == ()


def test_an_older_message_left_out_takes_its_images_with_it() -> None:
    history = History()
    ended_run(history, "x" * 1_000, image("a"))
    ended_run(history, "y" * 20)
    assert pinned(history, 400) == ()
