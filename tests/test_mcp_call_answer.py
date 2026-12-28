"""What a connector call's answer becomes, its text, and its undo recipe."""

import json
from dataclasses import replace
from functools import partial
from typing import Any

import pytest

from lamplighter.adapters.mcp import call_answer
from lamplighter.adapters.mcp.result_text import MOST_TEXT_BYTES, result_text
from lamplighter.adapters.mcp.undo_recipe import RESULT_LACKS_UNDO, pointed, recipe
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.ports import (
    BlobHandle,
    ConnectorRow,
    Failure,
    ImagePart,
    ToolResult,
    UndoRule,
)

UNDO = UndoRule(
    tool="delete_note",
    fixed={"hard": True},
    from_arguments={"why": "title"},
    from_result={"id": "/note/id"},
    from_result_items={},
    note="Made-up note.",
)
CHANGE = ConnectorRow(
    model_name="notes__add_note",
    server_tool="create_note",
    set_name="notes",
    action_class="compensable",
    seen_by_others=True,
    fixed={"folder": "inbox"},
    arguments_schema={"type": "object"},
    description="Made-up.",
    output_cap=2_000,
    target=("title",),
    undo=UNDO,
)
READ = replace(CHANGE, model_name="notes__list_notes", action_class="read", undo=None)
SENT = {"title": "Made-up title", "folder": "inbox"}


def text(*texts: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": t} for t in texts]}


# The text the model reads.


@pytest.mark.parametrize(
    ("result", "shown"),
    [
        (text("one", "two"), "one\n\ntwo"),
        ({"content": [], "structuredContent": {"b": 1, "a": "é"}}, '{"b":1,"a":"é"}'),
        (
            {**text("words"), "structuredContent": {"a": 1}},
            "words",
        ),
        (
            {
                "content": [
                    {"type": "image", "data": "aGVsbG8=", "mimeType": "image/png"},
                    {"type": "text", "text": "after"},
                    {"type": "resource", "resource": {"uri": "x:", "text": "héllo"}},
                    {"type": "resource", "resource": {"uri": "x:", "blob": "AA=="}},
                    {"type": "resource_link", "uri": "x:", "name": "made-up"},
                ],
            },
            "[image block, 8 bytes, not shown]\n\nafter\n\nhéllo\n\n"
            "[resource block, 4 bytes, not shown]\n\n"
            "[resource_link block, 0 bytes, not shown]",
        ),
        (
            {"content": [{"type": "audio", "data": "AA=="}], "structuredContent": {}},
            "{}\n\n[audio block, 4 bytes, not shown]",
        ),
        ({"content": []}, "[No text.]"),
        ({}, "[No text.]"),
        (text(""), "[No text.]"),
    ],
    ids=[
        "texts joined",
        "structure when there is no text",
        "text wins over structure",
        "other blocks in their order",
        "structure first, then a block",
        "empty",
        "no content",
        "one empty text",
    ],
)
def test_the_model_reads_texts_structure_and_one_line_per_block_with_neither(
    result: dict[str, Any], shown: str
) -> None:
    assert result_text(result) == shown


# What each answer becomes, with no image in it.

answer = partial(call_answer.answer, images={})


def test_a_read_s_result_is_its_text_and_changes_nothing() -> None:
    assert answer(READ, "notes", SENT, text("made-up")) == ToolResult(
        "made-up", is_error=False, effect="none"
    )


def test_a_read_the_server_says_failed_is_an_error_the_model_reads() -> None:
    got = answer(READ, "notes", SENT, {**text("no such note"), "isError": True})
    assert got == ToolResult("no such note", is_error=True, effect="none")


def test_an_error_the_model_reads_keeps_its_images() -> None:
    chart = ImagePart(BlobHandle("a" * 64, 9, "image/png"), 40, 30)
    result = {**text("no such note"), "isError": True}
    got = call_answer.answer(READ, "notes", SENT, result, {0: chart})
    assert isinstance(got, ToolResult) and got.images == (chart,)


def test_a_change_s_result_is_done_with_its_undo_recipe() -> None:
    result = {**text("added"), "structuredContent": {"note": {"id": "n-1"}}}
    got = answer(CHANGE, "notes", SENT, result)
    assert got == ToolResult(
        "added",
        is_error=False,
        effect="done",
        undo={
            "kind": "compensate",
            "v": 1,
            "server": "notes",
            "tool": "delete_note",
            "arguments": {"hard": True, "why": "Made-up title", "id": "n-1"},
            "note": "Made-up note.",
        },
    )


def test_a_change_with_no_undo_rule_keeps_the_plan_s_undo() -> None:
    got = answer(replace(CHANGE, undo=None), "notes", SENT, text("added"))
    assert got == ToolResult("added", is_error=False, effect="done", undo=None)


def test_a_change_the_server_says_failed_may_have_happened_and_keeps_its_words() -> (
    None
):
    got = answer(CHANGE, "notes", SENT, {**text("x" * 3_000), "isError": True})
    assert isinstance(got, Failure)
    assert (got.kind, got.effect) == ("unavailable", "unknown")
    assert got.message == (
        "notes__add_note said it failed. It may have changed something, so it is"
        " not tried again."
    )
    assert got.detail == {"server_text": "x" * 2_000}


def failed(kind: str, code: int | None = None, **more: Any) -> SessionFailure:
    return SessionFailure(kind, "Made-up session words.", code, **more)  # pyright: ignore[reportArgumentType]


# Each row: what the session gave, then the kind and effect for a read and
# for a change.
FAILURES = [
    (failed("protocol_error", -32021), "denied", "none", "none"),
    (failed("protocol_error", -32601), "unavailable", "none", "none"),
    (failed("protocol_error", -32022), "unavailable", "none", "none"),
    (failed("protocol_error", -32603), "unavailable", "none", "unknown"),
    (failed("sign_in_needed"), "needs_user", "none", "none"),
    (failed("throttled", retry_after_s=7), "throttled", "none", "none"),
    (failed("unreachable"), "unavailable", "none", "none"),
    (failed("server_ended"), "unavailable", "none", "unknown"),
    (failed("timed_out"), "timeout", "none", "unknown"),
    (failed("bad_reply"), "unavailable", "none", "unknown"),
    (failed("input_required"), "denied", "none", "unknown"),
]
FAILURE_IDS = [
    "a confirmation wanted",
    "no such method",
    "a tool it will not run",
    "an internal error",
    "sign in again",
    "wait",
    "no connection",
    "the connection broke",
    "no answer in time",
    "an answer not read",
    "input asked for",
]


@pytest.mark.parametrize(
    ("got", "kind", "read_effect", "change_effect"), FAILURES, ids=FAILURE_IDS
)
def test_each_failure_has_its_kind_and_a_change_s_may_have_happened(
    got: SessionFailure, kind: str, read_effect: str, change_effect: str
) -> None:
    for row, effect in ((READ, read_effect), (CHANGE, change_effect)):
        found = answer(row, "notes", SENT, got)
        assert isinstance(found, Failure)
        assert (found.kind, found.effect) == (kind, effect), row.action_class
        assert found.source == "ToolProvider/mcp"
        assert "Made-up session words." not in found.message


@pytest.mark.parametrize("row", [READ, CHANGE], ids=["read", "change"])
def test_arguments_the_server_refused_are_an_error_the_model_can_fix(
    row: ConnectorRow,
) -> None:
    said = failed("protocol_error", -32602, detail="title is too long")
    assert answer(row, "notes", SENT, said) == ToolResult(
        "notes refused the call's arguments: title is too long",
        is_error=True,
        effect="none",
        refused=True,
    )
    plain = failed("protocol_error", -32602)
    assert answer(row, "notes", SENT, plain) == ToolResult(
        "notes refused the call's arguments.",
        is_error=True,
        effect="none",
        refused=True,
    )


def test_a_wait_the_server_asked_for_is_kept_in_milliseconds() -> None:
    found = answer(READ, "notes", SENT, failed("throttled", retry_after_s=7))
    assert isinstance(found, Failure) and found.retry_after_ms == 7_000
    found = answer(READ, "notes", SENT, failed("throttled"))
    assert isinstance(found, Failure) and found.retry_after_ms is None


def test_the_server_s_own_words_and_code_are_kept_for_the_log_only() -> None:
    found = answer(READ, "notes", SENT, failed("protocol_error", -32603, detail="oops"))
    assert isinstance(found, Failure)
    assert found.detail == {
        "session": "protocol_error",
        "said": "Made-up session words.",
        "code": -32603,
        "server_text": "oops",
    }
    assert "oops" not in found.message


def test_a_sign_in_needed_says_how_to_sign_in() -> None:
    found = answer(CHANGE, "notes", SENT, failed("sign_in_needed"))
    assert isinstance(found, Failure)
    assert found.message == (
        "notes needs you to sign in again in the app, under Connections, or with"
        " lamplighter connectors sign-in notes."
    )


@pytest.mark.parametrize(
    "result",
    [
        {"content": "words"},
        {"content": ["words"]},
        {"content": [{"text": "no type"}]},
        {"content": [{"type": "text", "text": 1}]},
        {"content": [{"type": "text"}]},
        {"content": [], "isError": "yes"},
    ],
    ids=[
        "content a text",
        "a block a text",
        "a block with no type",
        "a text block's text a number",
        "a text block with no text",
        "isError a text",
    ],
)
def test_a_result_of_no_known_shape_is_an_answer_not_read(
    result: dict[str, Any],
) -> None:
    read = answer(READ, "notes", SENT, result)
    change = answer(CHANGE, "notes", SENT, result)
    assert isinstance(read, Failure) and (read.kind, read.effect) == (
        "unavailable",
        "none",
    )
    assert isinstance(change, Failure) and change.effect == "unknown"


@pytest.mark.parametrize(
    ("structure", "shown"),
    [([{"name": "main"}], '[{"name":"main"}]'), (None, "null"), (3, "3")],
    ids=["a list", "null", "a number"],
)
def test_a_structure_that_is_no_object_is_an_answer_like_any(
    structure: object, shown: str
) -> None:
    result: dict[str, Any] = {"content": [], "structuredContent": structure}
    read = answer(READ, "notes", SENT, result)
    change = answer(CHANGE, "notes", SENT, result)
    assert isinstance(read, ToolResult) and (read.text, read.is_error) == (shown, False)
    # A change that worked is never saved as one that may not have.
    assert isinstance(change, ToolResult) and change.effect == "done"
    beside = answer(READ, "notes", SENT, {**result, **text("words")})
    assert isinstance(beside, ToolResult) and beside.text == "words"


# The undo recipe.


@pytest.mark.parametrize(
    ("sent", "result"),
    [
        ({"folder": "inbox"}, {"structuredContent": {"note": {"id": "n-1"}}}),
        (SENT, {"structuredContent": {"note": {}}}),
        (SENT, {}),
        (SENT, {"structuredContent": {"note": ["n-1"]}}),
    ],
    ids=[
        "an argument the call did not send",
        "a pointer that finds nothing",
        "no structure",
        "a list where a table was pointed into",
    ],
)
def test_an_undo_the_result_does_not_feed_says_so(
    sent: dict[str, Any], result: dict[str, Any]
) -> None:
    assert recipe("notes", UNDO, sent, result) == RESULT_LACKS_UNDO


def test_an_undo_with_no_pointers_needs_no_structure_and_no_note() -> None:
    plain = UndoRule("delete_note", {}, {"id": "title"}, {}, {}, None)
    assert recipe("notes", plain, SENT, {}) == {
        "kind": "compensate",
        "v": 1,
        "server": "notes",
        "tool": "delete_note",
        "arguments": {"id": "Made-up title"},
    }


@pytest.mark.parametrize(
    ("pointer", "found"),
    [
        ("", ({"a/b": {"m~n": [10, 20]}, "": None},)),
        ("/a~1b/m~0n/1", (20,)),
        ("/a~1b/m~0n/0", (10,)),
        ("/", (None,)),
        ("/a~1b/m~0n/2", None),
        ("/a~1b/m~0n/-", None),
        ("/a~1b/m~0n/01", None),
        ("/a~1b/m~0n/" + "9" * 5_000, None),
        ("/a~1b/m~0n/١", None),
        ("/a/b", None),
        ("/a~01b", None),
    ],
    ids=[
        "the whole",
        "escapes and an index",
        "the first index",
        "an empty key holding null",
        "past the end",
        "the place after the end",
        "a leading zero",
        "thousands of digits",
        "a digit that is not ASCII",
        "a slash that was not escaped",
        "a tilde-zero-one is a tilde-one",
    ],
)
def test_a_json_pointer_finds_what_rfc_6901_says(
    pointer: str, found: tuple[object] | None
) -> None:
    value = {"a/b": {"m~n": [10, 20]}, "": None}
    assert pointed(value, pointer) == found


def test_a_pointer_that_finds_a_tilde_one_key() -> None:
    assert pointed({"~1": "made-up"}, "/~01") == ("made-up",)


def test_a_pointer_that_finds_null_gives_null_to_the_undo() -> None:
    made = recipe("notes", UNDO, SENT, {"structuredContent": {"note": {"id": None}}})
    assert made["arguments"] == {"hard": True, "why": "Made-up title", "id": None}


def test_the_whole_result_pointed_to_must_be_there() -> None:
    # The empty pointer names the whole structure, and an absent one is not
    # `null`.
    whole = UndoRule("restore_note", {}, {}, {"note": ""}, {}, None)
    assert recipe("notes", whole, SENT, {"content": []}) == RESULT_LACKS_UNDO
    made = recipe("notes", whole, SENT, {"structuredContent": None})
    assert made["arguments"] == {"note": None}


PAGES = UndoRule(
    tool="delete_pages",
    fixed={"confirmed": True},
    from_arguments={},
    from_result={},
    from_result_items={"ids": ("/pages", "/id")},
    note=None,
)
TWO_PAGES = {"pages": [{"id": "p-1", "url": "made-up"}, {"id": "p-2"}]}


@pytest.mark.parametrize(
    "result",
    [
        {"structuredContent": TWO_PAGES},
        text(json.dumps(TWO_PAGES)),
        {**text("Made-up words."), "structuredContent": TWO_PAGES},
    ],
    ids=["its structure", "the JSON of its one text", "structure before text"],
)
def test_an_undo_gathers_a_value_from_each_item_of_a_list(
    result: dict[str, Any],
) -> None:
    assert recipe("pages", PAGES, {}, result) == {
        "kind": "compensate",
        "v": 1,
        "server": "pages",
        "tool": "delete_pages",
        "arguments": {"confirmed": True, "ids": ["p-1", "p-2"]},
    }


@pytest.mark.parametrize(
    "result",
    [
        text(json.dumps(TWO_PAGES), "Made-up second text."),
        text("Made-up words."),
        text(json.dumps([TWO_PAGES])),
        text('{"pages": [{"id": NaN}]}'),
        {"content": [{"type": "image", "data": "made-up"}]},
        {"structuredContent": {"pages": []}},
        {"structuredContent": {"pages": [{"id": "p-1"}, {"url": "made-up"}]}},
        {"structuredContent": {"pages": {"id": "p-1"}}},
        {"structuredContent": None},
        {"structuredContent": {}, **text(json.dumps(TWO_PAGES))},
    ],
    ids=[
        "two texts",
        "a text that is not JSON",
        "JSON that is not an object",
        "JSON no save can hold",
        "a block that is not text",
        "an empty list",
        "an item without the value",
        "a table where a list was pointed to",
        "a null structure",
        "an empty structure before the text",
    ],
)
def test_a_list_the_result_does_not_give_whole_leaves_no_recipe(
    result: dict[str, Any],
) -> None:
    # Undoing only some of what a call made would look like the whole undo.
    assert recipe("pages", PAGES, {}, result) == RESULT_LACKS_UNDO


@pytest.mark.parametrize("words", ['"made-up"', "[1, 2]", "null"])
def test_only_a_json_object_in_a_text_is_a_structure(words: str) -> None:
    # The empty pointer takes the whole structure, whatever it is.
    whole = UndoRule("restore_note", {}, {}, {"note": ""}, {}, None)
    assert recipe("notes", whole, SENT, text(words)) == RESULT_LACKS_UNDO
    made = recipe("notes", whole, SENT, text('{"a": 1}'))
    assert made["arguments"] == {"note": {"a": 1}}


@pytest.mark.parametrize("before", ["", "a"], ids=["even", "odd"])
def test_a_text_past_the_most_bytes_is_cut_at_a_whole_character(before: str) -> None:
    # Each "é" is two bytes. One of the two texts puts the cut inside one.
    words = before + "é" * (MOST_TEXT_BYTES // 2 + 10)
    shown = result_text({"content": [{"type": "text", "text": words}]})
    assert len(shown.encode("utf-8")) <= MOST_TEXT_BYTES
    kept, note = shown.split("\n\n")
    assert kept == words[: len(kept)]
    # The note's line and the blank line before it, and at most one byte
    # of a character cut in two, are all that is left out.
    assert len(kept.encode("utf-8")) >= MOST_TEXT_BYTES - len(note) - 2 - 1
    assert note == (
        "[The text was cut at 8,388,608 bytes. The server sent"
        f" {len(words.encode('utf-8')):,}.]"
    )


def test_a_text_of_the_most_bytes_is_kept_whole() -> None:
    words = "a" * MOST_TEXT_BYTES
    assert result_text({"content": [{"type": "text", "text": words}]}) == words


def test_many_small_blocks_cannot_grow_past_the_most_bytes() -> None:
    blocks = [{"type": "image", "data": ""}] * 400_000
    shown = result_text({"content": blocks})
    assert len(shown.encode("utf-8")) <= MOST_TEXT_BYTES
    assert shown.rsplit("\n\n", 1)[1].startswith("[The text was cut at 8,388,608")
