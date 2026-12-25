"""Images a tool gave: how they are saved, and how the model is shown them."""

import asyncio
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from lamplighter.adapters import ScriptedReply, ScriptedTool, ScriptedTools
from lamplighter.core import harness_texts, rebuild_messages, run_turn
from lamplighter.core.context_build import Built, build_request, room_of
from lamplighter.core.pinned import pinned_images
from lamplighter.core.prompt_front import Front
from lamplighter.core.session_images import images_of, session_images
from lamplighter.core.token_estimate import fixed_rate
from lamplighter.core.work_log import work_log
from lamplighter.ports import (
    BlobHandle,
    Failure,
    ImagePart,
    JsonObject,
    Message,
    TextPart,
    ToolCallPart,
    ToolResult,
    ToolResultPart,
    ToolSpec,
    Usage,
    image_squares,
    to_plain,
)
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import CONTEXT, SESSION, SPEC, History, call, inbound
from tests.waiting_clock import JumpingClock

NOTE = TextPart(harness_texts.IMAGE_WORDS_NOTE)
FRONT = Front((ToolSpec("wait", "Wait a while.", {"type": "object"}),), ("Made up.",))
LIMIT = 1_000_000
USAGE = Usage(input_uncached=100, cache_read=0, cache_write=0, output=20)
CALLS = ("tool_calls", USAGE)


def image(name: str, width: int = 280, height: int = 140) -> ImagePart:
    return ImagePart(BlobHandle(name * 64, 1_000, "image/png"), width, height)


def label(number: int) -> TextPart:
    return TextPart(f"[Image {number}, 280 by 140 pixels]")


def looked(history: History, *results: Sequence[ImagePart], text: str = "Ok.") -> int:
    """Add one reply with a call for each result, and give its last result's seq."""
    first = len(history.events)
    calls = [call(f"call_{first}_{n}") for n in range(len(results))]
    history.request()
    history.reply(*calls, reason="tool_calls")
    seq = 0
    for made, images in zip(calls, results, strict=True):
        history.intent(made)
        seq = history.result(made, text, images=tuple(images)).seq
    return seq


def shown(messages: Sequence[Message]) -> list[tuple[Any, ...]]:
    return [
        part.images
        for message in messages
        for part in message.parts
        if isinstance(part, ToolResultPart)
    ]


def built_of(history: History, limit: int = LIMIT) -> Built:
    built = build_request(history.events, FRONT, CONTEXT, SPEC.models[0], limit)
    assert not isinstance(built, Failure), built
    return built


def test_a_tool_s_images_are_saved_with_its_result_and_mark_the_session() -> None:
    async def look(arguments: JsonObject) -> ToolResult:
        del arguments
        return ToolResult("A chart.", False, "none", images=(image("a"),))

    asks = ScriptedReply((ToolCallPart("c1", "look", {}),), "tool_calls", USAGE)
    says = ScriptedReply((TextPart("Seen."),), "end", USAGE)
    model = ModelByRequest(in_order(asks, says))
    # The tool itself is one whose text is trusted.
    tools = ScriptedTools([ScriptedTool(ToolSpec("look", "Look.", {}), look)])
    loop = in_memory(model, JumpingClock(), tools)

    async def scene() -> Any:
        await loop.inbox.accept(inbound("m1", "Look."))
        await run_turn(SESSION, SPEC, loop.deps)
        return await loop.events(SESSION)

    (saved,) = [e.payload for e in asyncio.run(scene()) if e.type == "tool_result"]
    assert images_of(saved) == (image("a"),)
    assert saved["tainted"] is True


def test_the_zoom_is_given_the_file_of_the_number_the_model_named() -> None:
    given: list[JsonObject] = []

    async def zoom(arguments: JsonObject) -> ToolResult:
        given.append(arguments)
        return ToolResult("A part.", False, "none", images=(image("b"),))

    asks = [
        ScriptedReply((ToolCallPart(f"c{n}", "zoom_image", {"image": n}),), *CALLS)
        for n in (1, 2)
    ]
    says = ScriptedReply((TextPart("Seen."),), "end", USAGE)
    tools = ScriptedTools([ScriptedTool(ToolSpec("zoom_image", "Zoom.", {}), zoom)])
    model = ModelByRequest(in_order(*asks, says))
    loop = in_memory(model, JumpingClock(), tools)

    async def scene() -> None:
        asked = replace(inbound("m1", "Look."), images=(image("a"),))
        await loop.inbox.accept(asked)
        await run_turn(SESSION, SPEC, loop.deps)

    asyncio.run(scene())
    # The second number is the image the first zoom gave.
    assert [arguments["kept"] for arguments in given] == [
        to_plain(image("a")),
        to_plain(image("b")),
    ]


def test_each_image_of_a_result_follows_its_label_and_a_note_comes_last() -> None:
    history = History().start("Look.")
    a, b = image("a"), image("b")
    looked(history, [a, b])
    expected = [(label(1), a, label(2), b, NOTE)]
    rebuilt = rebuild_messages(history.events)
    assert not isinstance(rebuilt, Failure)
    assert shown(rebuilt) == expected
    assert shown(built_of(history).messages) == expected


def test_a_message_s_images_and_a_tool_s_share_one_count() -> None:
    history = History().start("Look.")
    looked(history, [image("a")])
    looked(history, [], [image("b")])
    assert shown(built_of(history).messages) == [
        (label(1), image("a"), NOTE),
        (),
        (label(2), image("b"), NOTE),
    ]
    assert session_images(history.events) == (image("a"), image("b"))


def test_an_image_takes_the_tokens_it_costs_in_the_estimate() -> None:
    plain, seen = History().start("Look."), History().start("Look.")
    looked(plain, [])
    looked(seen, [image("a", 2_800, 1_400)])
    more = built_of(seen).estimate - built_of(plain).estimate
    squares = image_squares(2_800, 1_400)
    assert squares <= more <= squares + 200


def test_a_trim_takes_images_out_and_leaves_their_numbers() -> None:
    history = History().start("Look.")
    first = looked(history, [image("a")])
    looked(history, [image("b")])
    history.trimmed(first + 1)
    out = TextPart(harness_texts.image_taken_out(1, 280, 140))
    # The short text beside it stays, as it would with no image.
    texts = [
        part.text
        for message in built_of(history).messages
        for part in message.parts
        if isinstance(part, ToolResultPart)
    ]
    assert texts == ["Ok.", "Ok."]
    assert shown(built_of(history).messages) == [
        (out,),
        (label(2), image("b"), NOTE),
    ]


def test_the_images_of_one_reply_keep_to_a_result_s_share_of_the_room() -> None:
    history = History().start("Look.")
    each = image_squares(280, 140)
    looked(history, [image("a")], [image("b"), image("c")])
    looked(history, [image("d")])
    # A limit whose share for one result holds two of these images.
    limit = 200 * each
    while room_of(FRONT, CONTEXT, limit) * CONTEXT.result_permille // 1_000 > 2 * each:
        limit -= 1
    left_out = TextPart(harness_texts.image_not_shown(3, 280, 140))
    assert shown(built_of(history, limit).messages) == [
        (label(1), image("a"), NOTE),
        (label(2), image("b"), left_out, NOTE),
        (label(4), image("d"), NOTE),
    ]


def test_the_log_a_summary_reads_names_a_result_s_images() -> None:
    history = History().start("Look.")
    looked(history, [image("a")])
    log = work_log(built_of(history).messages)
    assert '"result": "Ok.", "images": "[Image 1, 280 by 140 pixels]' in log


def test_after_a_summary_your_image_keeps_the_number_it_had() -> None:
    history = History().start("Look.")
    looked(history, [image("a")])
    said = {"text": "And this?", "images": [to_plain(image("b"))]}
    history.add("user_message", said)
    parts = pinned_images(
        history.events, len(history.events) + 1, 10_000, fixed_rate(2)
    )
    assert parts == (label(2), image("b"))
