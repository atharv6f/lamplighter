"""An open account's tools are called through one tool, and saved by their own names."""

import asyncio
from dataclasses import replace

import pytest

from lamplighter.adapters import ScriptedTool, ScriptedTools
from lamplighter.core import Account
from lamplighter.core.account_calls import (
    USE_ACCOUNT_TOOL,
    USE_ENTRY,
    ThroughOne,
    as_model_called,
    through_one,
    use_entry,
)
from lamplighter.core.account_picks import SavedPick, saved_pick
from lamplighter.core.arguments_check import unsupported
from lamplighter.core.refusal import is_refusal
from lamplighter.core.reply import Reply
from lamplighter.ports import (
    JsonObject,
    JsonValue,
    Message,
    StopEvent,
    TextPart,
    ToolCallPart,
    ToolResult,
    ToolSpec,
    from_stored,
)
from tests.loop_kit import in_memory
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION
from tests.test_connector_loading import (
    GRANTED,
    NOTES,
    SCHEMA,
    answered,
    calls_then_ends,
    one_run,
    opening,
    results,
)

FIND = ToolSpec("notes__find", "Find a made-up note.", SCHEMA)
LISTED = (USE_ENTRY.spec,)


def through(call_id: str, arguments: JsonObject) -> ToolCallPart:
    return ToolCallPart(call_id, USE_ACCOUNT_TOOL, arguments)


def replied(*calls: ToolCallPart) -> Reply:
    end = StopEvent("tool_calls", "tool_calls", None, 0)
    return Reply(Message("assistant", (TextPart("I look."), *calls)), None, end)


def picked(call_id: str, name: str, *, several: bool) -> dict[str, SavedPick]:
    account = Account("notes2", "notes", "Notes", name)
    made = saved_pick(call_id, account, "main", several=several, asked_as=call_id)
    return {call_id: from_stored(SavedPick, made)}


def test_a_call_is_sent_back_as_its_model_made_it() -> None:
    saved = replied(
        ToolCallPart("c1", "notes2__find", {"words": "kiln"}),
        ToolCallPart("c2", "note", {}),
    ).message
    asked: JsonObject = {"tool": "notes__find", "arguments": {"words": "kiln"}}
    alone = picked("c1", "Garden", several=False)
    assert as_model_called(saved, LISTED, alone).parts[1:] == (
        through("c1", asked),
        ToolCallPart("c2", "note", {}),
    )
    # Of two accounts it says which, though it was code that picked it.
    of_two = picked("c1", "Garden", several=True)
    shown = as_model_called(saved, LISTED, of_two).parts[1]
    assert shown == through("c1", {**asked, "account": "Garden"})
    # In the schema's order, since a model writes a call as it saw one written.
    assert isinstance(shown, ToolCallPart) and shown.arguments is not None
    assert list(shown.arguments) == ["tool", "arguments", "account"]


def test_a_call_saved_before_there_were_picks_keeps_its_name() -> None:
    saved = replied(ToolCallPart("c1", "notes__find", {})).message
    asked: JsonObject = {"tool": "notes__find", "arguments": {}}
    assert as_model_called(saved, LISTED, {}).parts[1] == through("c1", asked)


def test_a_request_that_lists_an_account_s_tool_shows_its_calls_by_name() -> None:
    # A job is given its accounts at start and calls their tools directly.
    message = replied(ToolCallPart("c1", "notes__find", {})).message
    assert as_model_called(message, (FIND,), {}) == message
    assert as_model_called(message, (FIND, *LISTED), {}) == message


def test_a_call_through_the_one_tool_reads_as_what_it_asks_for() -> None:
    asked = through("c1", {"tool": "notes__find", "arguments": {"words": "kiln"}})
    assert through_one(asked) == ThroughOne("notes", "find", {"words": "kiln"}, None)
    # Models leave the arguments out for a tool that takes none.
    bare = through("c1", {"tool": "notes__find", "account": "Garden"})
    assert through_one(bare) == ThroughOne("notes", "find", {}, "Garden")


@pytest.mark.parametrize(
    "arguments",
    [
        {"tool": "note", "arguments": {}},
        {"tool": 4, "arguments": {}},
        {"tool": "notes__find", "arguments": "words"},
        {"tool": "notes__find", "arguments": {}, "words": "kiln"},
        {"tool": "notes__find", "arguments": {}, "account": 2},
        {"arguments": {}},
    ],
)
def test_a_call_that_asks_for_no_account_s_tool_is_none(
    arguments: dict[str, JsonValue],
) -> None:
    assert through_one(through("c1", arguments)) is None


def test_a_call_whose_arguments_did_not_parse_stays_as_it_is() -> None:
    broken = ToolCallPart("c1", USE_ACCOUNT_TOOL, None, "{", "it ends early")
    assert through_one(broken) is None
    own = replied(replace(broken, name="notes__find")).message
    assert as_model_called(own, LISTED, {}) == own


def test_the_one_tool_takes_an_account_only_where_an_app_has_two() -> None:
    one = Account("notes", "notes", "Notes", "Garden")
    other = Account("mail", "mail", "Mail", "Mail")
    assert use_entry([one, other]) == USE_ENTRY
    with_two = use_entry([one, other, replace(one, id="notes2")]).spec.arguments_schema
    properties = with_two["properties"]
    assert isinstance(properties, dict) and "account" in properties
    assert with_two["required"] == ["tool", "arguments"]
    assert unsupported(with_two) == ()


def test_the_one_tool_s_schema_is_one_the_check_reads() -> None:
    assert unsupported(USE_ENTRY.spec.arguments_schema) == ()


def test_a_wrong_call_is_answered_with_where_the_right_ones_are() -> None:
    async def scenario() -> None:
        unnamed = through("c2", {"tool": "find", "arguments": {}})
        unknown = through("c3", {"tool": "notes__lose", "arguments": {}})
        misfit = through("c4", {"tool": "notes__find", "arguments": {}})
        model = ModelByRequest(
            calls_then_ends((opening("c1", "notes"),), (unnamed, unknown, misfit))
        )
        loop = in_memory(model, tools=ScriptedTools([needs_a_day()]))
        await one_run(loop, replace(GRANTED, connector_sets=(NOTES,)))
        _, *answers = results(await loop.events(SESSION))
        assert [answer["is_error"] for answer in answers] == [True] * 3
        assert all(is_refusal(answer) for answer in answers)
        assert [answer["text"] for answer in answers] == [
            "find is not an account's tool. The answer to opening an account lists"
            " its tools by their full names. Call any other tool by itself.",
            "There is no open account's tool named notes__lose. open_notes lists"
            " that account's.",
            "The arguments for notes__find do not fit its schema: day: is required."
            " Send the call again with arguments that fit. open_notes lists them"
            " again.",
        ]

    asyncio.run(scenario())


def test_reads_of_an_open_account_in_one_reply_run_at_the_same_time() -> None:
    # Nobody answers the first until the second has started too.
    both = asyncio.Barrier(2)

    async def meets(arguments: JsonObject) -> ToolResult:
        await both.wait()
        return ToolResult(f"{arguments['words']} found.", False, "none")

    async def scenario() -> None:
        asked = [
            through(call_id, {"tool": "notes__find", "arguments": {"words": words}})
            for call_id, words in (("c2", "kiln"), ("c3", "glaze"))
        ]
        model = ModelByRequest(
            calls_then_ends((opening("c1", "notes"),), (asked[0], asked[1]))
        )
        find = ScriptedTool(FIND, meets, beside_others=True)
        loop = in_memory(model, tools=ScriptedTools([find]))
        async with asyncio.timeout(10):
            await one_run(loop, replace(GRANTED, connector_sets=(NOTES,)))
        _, *answers = results(await loop.events(SESSION))
        texts = [answer["text"] for answer in answers]
        assert texts == ["kiln found.", "glaze found."]

    asyncio.run(scenario())


def needs_a_day() -> ScriptedTool:
    schema: JsonObject = {
        "type": "object",
        "properties": {"day": {"type": "string"}},
        "required": ["day"],
    }
    return ScriptedTool(ToolSpec("notes__find", "Find a note.", schema), answered)
