"""A run lists a connector tool only when it is granted and its set is loaded."""

import asyncio
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest

from lamplighter.adapters import (
    ScriptedBreak,
    ScriptedReply,
    ScriptedTool,
    ScriptedTools,
)
from lamplighter.core import (
    Account,
    NamedModel,
    Route,
    RunningSessions,
    RunSpec,
    TurnEnd,
    harness_texts,
    run_turn,
)
from lamplighter.core.account_calls import USE_ACCOUNT_TOOL
from lamplighter.core.connector_grant import (
    GrantedSet,
    account_tools,
    granted_sets,
    is_connector_name,
    loaded_before_reply,
    loaded_sets,
    named_account,
    narrowed_sets,
    offered_entries,
    open_name,
    server_of,
)
from lamplighter.core.open_account import (
    WithOpenings,
    open_answer,
    run_entries,
)
from lamplighter.core.reply import Reply
from lamplighter.core.taint import holds_outside_text
from lamplighter.ports import (
    RUN_STARTED,
    ConnectorServer,
    ConnectorSet,
    Event,
    EventLog,
    Failure,
    JsonObject,
    Message,
    ModelRequest,
    NewEvent,
    SessionInfo,
    SessionState,
    StopEvent,
    TextPart,
    ToolCallPart,
    ToolResult,
    ToolResultPart,
    ToolSpec,
    Usage,
    to_plain,
)
from tests.loop_kit import Loop, in_memory
from tests.model_by_request import Choose, ModelByRequest, assistant_turns
from tests.model_samples import PROFILE
from tests.run_history import (
    PRICES,
    SESSION,
    SPEC,
    History,
    changed,
    inbound,
    reply_payload,
)
from tests.test_connector_approval import TOOLS, approved, mapping
from tests.test_memory_tools import MEMORY
from tests.test_token_estimate import asked

SCHEMA: JsonObject = {"type": "object", "properties": {}}
NOTES = GrantedSet("notes.read", "Read made-up notes.", ("notes__find",))
FILES = GrantedSet("files.read", "Read made-up files.", ("files__get",))
SETS = (FILES, NOTES)
MINE = Account("notes", "notes", "Notes", "Garden")
CALENDAR = Account("cal", "cal", "Google Calendar", "Google Calendar")
GRANTED = replace(SPEC, connector_sets=SETS)


# What a chat with both accounts closed lists.
CLOSED = ["note", "open_files", "open_notes", "use_account_tool"]
# What opening the notes answers, with their one tool described.
NOTES_OPEN = (
    "Notes is open. Call them with use_account_tool:\n"
    "notes__find: Find a made-up note.\n"
    'Arguments: {"type":"object","properties":{}}'
)
# The last words of every opening.
UNSEEN = f"\n\n{harness_texts.NOT_FOUND_THERE}"


async def answered(arguments: JsonObject) -> ToolResult:
    del arguments
    return ToolResult("A made-up answer.", False, "none")


def tools(description: str = "Find a made-up note.") -> ScriptedTools:
    """Give one tool of your own and three connector tools, one never granted."""
    return ScriptedTools(
        [
            ScriptedTool(ToolSpec("note", "Note a thing.", SCHEMA), answered),
            ScriptedTool(ToolSpec("notes__find", description, SCHEMA), answered),
            ScriptedTool(
                ToolSpec("files__get", "Get a made-up file.", SCHEMA), answered
            ),
            ScriptedTool(ToolSpec("files__delete", "Delete a file.", SCHEMA), answered),
        ]
    )


def calls_then_ends(*steps: tuple[ToolCallPart, ...]) -> Choose:
    """Give a model that makes each step's calls in turn, then ends."""

    def choose(request: ModelRequest) -> ScriptedReply:
        turn = assistant_turns(request)
        if turn < len(steps):
            return ScriptedReply(steps[turn], "tool_calls")
        return ScriptedReply((TextPart("Done."),), "end")

    return choose


def opening(call_id: str, server: str) -> ToolCallPart:
    return ToolCallPart(call_id, open_name(server), {})


def find(call_id: str) -> ToolCallPart:
    """Give a call of the notes' tool, as a model makes it."""
    asked: JsonObject = {"tool": "notes__find", "arguments": {}}
    return ToolCallPart(call_id, USE_ACCOUNT_TOOL, asked)


async def one_run(
    loop: Loop,
    spec: RunSpec,
    native_id: str = "n1",
    text: str = "Find my made-up note.",
) -> None:
    accepted = await loop.inbox.accept(inbound(native_id, text))
    assert not isinstance(accepted, str)
    await run_turn(SESSION, spec, loop.deps)


def results(events: tuple[Event, ...]) -> list[JsonObject]:
    return [dict(event.payload) for event in events if event.type == "tool_result"]


def listed_names(request: ModelRequest) -> list[str]:
    return [tool.name for tool in request.tools]


def told(request: ModelRequest) -> str:
    """Give what a request says of tools: its list, and what its tools answered."""
    described = [tool.description for tool in request.tools]
    answers = [
        part.text
        for message in request.messages
        for part in message.parts
        if isinstance(part, ToolResultPart)
    ]
    return "\n".join([*described, *answers])


def test_an_account_s_tools_are_those_of_all_its_sets() -> None:
    more = GrantedSet("notes.write", "Write made-up notes.", ("notes__add",))
    assert account_tools((*SETS, more), kept_here=False) == {
        "files": ("files__get",),
        "notes": ("notes__find", "notes__add"),
    }


def test_two_accounts_of_an_app_are_given_to_a_job_by_the_names_you_see() -> None:
    work = replace(MINE, name="Work")
    home = Account("notes2", "notes", "Notes", "Home", use="private", main=False)
    both = (
        replace(NOTES, account=work),
        GrantedSet("notes2.read", "Read made-up notes.", ("notes2__find",), home),
    )
    assert account_tools(both, kept_here=True) == {
        "Notes: Work": ("notes__find",),
        "Notes: Home": ("notes2__find",),
    }
    # The one for kept chats isn't there in the others, not even by a name.
    assert account_tools(both, kept_here=False) == {"notes": ("notes__find",)}


def test_a_closed_account_s_tool_is_unknown_and_a_tool_to_open_it_is_listed() -> None:
    async def scenario() -> None:
        model = ModelByRequest(calls_then_ends((find("call_1"),)))
        loop = in_memory(model, tools=tools())
        await one_run(loop, GRANTED)
        assert listed_names(model.requests[0]) == CLOSED
        [result] = results(await loop.events(SESSION))
        assert result["harness"] == "unknown_tool" and result["is_error"] is True
        assert result["text"] == (
            "There is no open account's tool named notes__find. open_notes lists"
            " that account's."
        )

    asyncio.run(scenario())


def test_an_opening_describes_the_account_s_tools_and_the_list_stays_the_same() -> None:
    async def scenario() -> None:
        model = ModelByRequest(
            calls_then_ends((opening("call_1", "notes"),), (find("call_1"),))
        )
        loop = in_memory(model, tools=tools())
        await one_run(loop, GRANTED)
        loaded, found = results(await loop.events(SESSION))
        assert loaded["text"] == NOTES_OPEN + UNSEEN
        assert loaded["is_error"] is False
        # The descriptions it brings are the server's words, not yours.
        assert loaded["tainted"] is True
        assert found["text"] == "A made-up answer."
        # The model is shown the call as it made it, not as it was saved.
        *_, asked, _ = model.requests[2].messages
        assert asked.parts == (find("call_1"),)
        # So a provider's cache of the tools holds for the whole chat.
        assert [listed_names(sent) for sent in model.requests] == [CLOSED] * 3
        assert all(sent.tools == model.requests[0].tools for sent in model.requests)
        # A tool of no granted set is never told of, whatever is loaded.
        assert all("files__delete" not in told(sent) for sent in model.requests)

    asyncio.run(scenario())


def test_with_every_set_loaded_nothing_is_left_to_open() -> None:
    async def scenario() -> None:
        model = ModelByRequest(calls_then_ends())
        loop = in_memory(model, tools=tools())
        spec = replace(GRANTED, preloaded_sets=("files.read", "notes.read"))
        await one_run(loop, spec)
        assert listed_names(model.requests[0]) == ["files__get", "note", "notes__find"]

    asyncio.run(scenario())


def test_a_run_with_no_sets_lists_no_connector_tool() -> None:
    async def scenario() -> None:
        model = ModelByRequest(calls_then_ends())
        loop = in_memory(model, tools=tools())
        await one_run(loop, SPEC)
        assert listed_names(model.requests[0]) == ["note"]

    asyncio.run(scenario())


def test_a_set_stays_loaded_for_a_later_run_of_the_session() -> None:
    async def scenario() -> None:
        by_turn = {0: opening("call_1", "notes"), 2: find("call_2")}

        def choose(request: ModelRequest) -> ScriptedReply:
            call = by_turn.get(assistant_turns(request))
            if call is None:
                return ScriptedReply((TextPart("Done."),), "end")
            return ScriptedReply((call,), "tool_calls")

        loop = in_memory(ModelByRequest(choose), tools=tools())
        await one_run(loop, GRANTED)
        await one_run(loop, GRANTED, "n2")
        *_, found = results(await loop.events(SESSION))
        assert found["text"] == "A made-up answer."

    asyncio.run(scenario())


def test_a_set_too_large_for_a_model_s_limit_is_not_loaded() -> None:
    async def scenario() -> None:
        # 120,000 bytes at 2 a token is 60,000 tokens: twice that is over
        # the made-up model's limit of 100,000.
        model = ModelByRequest(
            calls_then_ends((opening("call_1", "notes"),), (find("call_2"),))
        )
        loop = in_memory(model, tools=tools("x" * 120_000))
        await one_run(loop, GRANTED)
        refused, unknown = results(await loop.events(SESSION))
        assert refused["is_error"] is True
        assert str(refused["text"]).startswith(
            "Not opened: with Notes the tools and the system texts would take about "
        )
        assert str(refused["text"]).endswith(
            "and made-up can hold 100000, which needs twice that."
        )
        assert unknown["harness"] == "unknown_tool"

    asyncio.run(scenario())


def test_an_account_opened_in_a_replaced_run_takes_no_room_from_another() -> None:
    async def scenario() -> None:
        # Either account fits alone, and the two together do not.
        big = ScriptedTools(
            [
                ScriptedTool(ToolSpec(name, "x" * 60_000, SCHEMA), answered)
                for name in ("notes__find", "files__get")
            ]
        )

        def choose(request: ModelRequest) -> ScriptedReply:
            if assistant_turns(request) > 0:
                return ScriptedReply((TextPart("Done."),), "end")
            asked = request.messages[0].parts[-1]
            assert isinstance(asked, TextPart)
            server = "files" if "file" in asked.text else "notes"
            return ScriptedReply((opening("call_1", server),), "tool_calls")

        loop = in_memory(ModelByRequest(choose), tools=big)
        await one_run(loop, GRANTED)
        await loop.inbox.accept(changed("n2", "Get my file instead.", of="n1"))
        await run_turn(SESSION, GRANTED, loop.deps)
        opened = results(await loop.events(SESSION))
        assert [each["is_error"] for each in opened] == [False, False]

    asyncio.run(scenario())


def reply_event(seq: int, *calls: ToolCallPart) -> Event:
    reply = Reply(
        Message("assistant", calls),
        None,
        StopEvent(
            reason="tool_calls",
            provider_reason="tool_calls",
            model_reported=None,
            skipped=0,
        ),
    )
    return event(seq, "model_response", cast(JsonObject, to_plain(reply)))


def event(seq: int, kind: str, payload: JsonObject) -> Event:
    return Event(
        session_id=SESSION,
        seq=seq,
        pos=seq,
        event_id=f"made-up-{seq}",
        type=kind,
        v=1,
        at="2026-11-29T10:00:00.000Z",
        payload=payload,
        run_id="run_1",
        step=1,
        cause=None,
        duration_ms=None,
    )


def asking(
    model: str = "made-up", size: int = 1, tokens: int | None = None
) -> tuple[Event, ...]:
    """Give a request of `model`, and its reply where the model counted `tokens`."""
    history = History()
    request = asked(history, model, size)
    if tokens is not None:
        usage = Usage(input_uncached=tokens, cache_read=0, cache_write=0, output=1)
        reply = reply_payload((TextPart("Yes."),), "end", usage, None, None)
        history.add("model_response", reply, cause=request.event_id)
    return tuple(history.events)


def result_event(seq: int, call_id: str, is_error: bool) -> Event:
    return event(seq, "tool_result", {"call_id": call_id, "is_error": is_error})


def test_a_set_is_loaded_only_by_a_result_that_is_no_error() -> None:
    events = [
        reply_event(1, opening("call_1", "notes"), opening("call_2", "files")),
        result_event(2, "call_1", False),
        result_event(3, "call_2", True),
    ]
    assert loaded_sets(SETS, (), events) == frozenset({"notes.read"})
    assert loaded_sets(SETS, ("files.read",), events) == frozenset(
        {"files.read", "notes.read"}
    )


def test_a_result_is_matched_to_the_calls_of_the_reply_before_it() -> None:
    # Call ids are unique only inside one reply: the second reply's
    # call_1 is another call, so its result loads nothing.
    events = [
        reply_event(1, opening("call_1", "notes")),
        result_event(2, "call_1", True),
        reply_event(3, find("call_1")),
        result_event(4, "call_1", False),
    ]
    assert loaded_sets(SETS, (), events) == frozenset()


def test_a_kill_before_the_result_gives_the_same_answer_again() -> None:
    # The intent is saved and the result is not: the answer is worked out
    # from the events before it, so the call run again says the same.
    events = [*asking(), reply_event(1, opening("call_1", "notes"))]
    listed = tools().list_tools()
    first = open_answer("notes", GRANTED, events, listed)
    intent = event(2, "tool_intent", {"call_id": "call_1", "name": "open_notes"})
    assert open_answer("notes", GRANTED, [*events, intent], listed) == first
    assert first == ToolResult(NOTES_OPEN, False, "none")


def test_only_a_name_with_two_underscores_is_a_connector_tool_s() -> None:
    assert is_connector_name("notes__find")
    assert not is_connector_name("note") and not is_connector_name("load_skill")
    listed = tools().list_tools()
    kept = offered_entries(listed, (NOTES,), frozenset({"notes.read"}))
    assert [entry.spec.name for entry in kept] == ["note", "notes__find"]


def test_an_account_is_opened_by_a_read_named_after_it() -> None:
    more = GrantedSet("notes.write", "Add a note.", ("notes__add",))
    calendar = GrantedSet("cal", "Read days.", ("cal__list",), CALENDAR)
    spec = replace(SPEC, connector_sets=(calendar, NOTES, more))
    entries = run_entries(tools().list_tools(), spec, frozenset())
    cal, notes = (each for each in entries if each.spec.name.startswith("open_"))
    # Both sets of the notes are behind one tool.
    assert notes.spec == ToolSpec(
        "open_notes",
        "Open the user's Notes account, so you can use its tools. Read made-up notes."
        " Add a note. Call it first when the answer may be in Notes.",
        {"type": "object", "properties": {}, "additionalProperties": False},
    )
    # An account the app knows is called what the app calls it.
    assert cal.spec.name == "open_cal"
    assert "the user's Google Calendar account" in cal.spec.description
    assert notes.action_class == "read"
    assert not (notes.outward or notes.seen_by_others)
    # Opening it brings the server's own descriptions into the prompt.
    assert notes.taints


def test_what_a_server_says_of_its_tools_is_not_read_before_its_account_is_open() -> (
    None
):
    async def scenario() -> None:
        model = ModelByRequest(
            calls_then_ends((opening("call_1", "notes"),), (find("call_2"),))
        )
        loop = in_memory(model, tools=tools("The server's own words."))
        await one_run(loop, GRANTED)
        closed, opened, _ = (told(request) for request in model.requests)
        assert "The server's own words." not in closed
        assert "The server's own words." in opened

    asyncio.run(scenario())


def test_opening_an_account_loads_every_set_of_it_and_no_other() -> None:
    more = GrantedSet("notes.write", "Add a note.", ("notes__add",))
    sets = (FILES, NOTES, more)
    events = [
        reply_event(1, opening("call_1", "notes")),
        result_event(2, "call_1", False),
    ]
    assert loaded_sets(sets, (), events) == {"notes.read", "notes.write"}


def test_the_session_s_memory_index_counts_in_the_size() -> None:
    # The set alone fits, and with a large memory index the front does not.
    snapshot = event(1, "memory_snapshot", {"text": "x" * 120_000})
    listed = tools().list_tools()
    with_memory = replace(GRANTED, memory=MEMORY)
    assert not open_answer("notes", with_memory, asking(), listed).is_error
    assert open_answer("notes", with_memory, [*asking(), snapshot], listed).is_error


def test_two_calls_of_one_id_in_a_reply_are_kept_apart() -> None:
    # Two calls of one reply may share an id: each result belongs to the
    # first such call with none yet, as the run's view has it.
    note = ToolCallPart("call_1", "note", {})
    refused_then_noted = [
        reply_event(1, opening("call_1", "notes"), note),
        result_event(2, "call_1", True),
        result_event(3, "call_1", False),
    ]
    assert loaded_sets(SETS, (), refused_then_noted) == frozenset()
    loaded_then_refused = [
        reply_event(1, opening("call_1", "files"), opening("call_1", "notes")),
        result_event(2, "call_1", False),
        result_event(3, "call_1", True),
    ]
    assert loaded_sets(SETS, (), loaded_then_refused) == frozenset({"files.read"})


def test_a_reply_that_is_not_whole_leaves_the_calls_of_the_one_before() -> None:
    cut = Reply(
        Message("assistant", ()),
        None,
        StopEvent(reason="end", provider_reason="end", model_reported=None, skipped=0),
    )
    events = [
        reply_event(1, opening("call_1", "notes")),
        event(2, "model_response", cast(JsonObject, to_plain(cut))),
        result_event(3, "call_1", False),
    ]
    assert loaded_sets(SETS, (), events) == frozenset({"notes.read"})
    # The reply that is not whole is not the newest reply either.
    assert loaded_before_reply(SETS, (), events) == frozenset()


def test_the_sets_before_the_newest_reply_leave_out_what_it_loaded() -> None:
    events = [
        reply_event(1, opening("call_1", "notes")),
        result_event(2, "call_1", False),
        reply_event(3, opening("call_1", "files")),
        result_event(4, "call_1", False),
    ]
    assert loaded_before_reply(SETS, ("x.y",), events) == frozenset(
        {"x.y", "notes.read"}
    )
    assert loaded_sets(SETS, ("x.y",), events) == frozenset(
        {"x.y", "notes.read", "files.read"}
    )


def test_a_reply_s_calls_are_checked_against_the_list_its_request_had() -> None:
    async def scenario() -> None:
        # The connector tool is called in the reply that loads its set, so
        # the model never saw its schema: it is an unknown tool.
        model = ModelByRequest(
            calls_then_ends((opening("call_1", "notes"), find("call_2")))
        )
        loop = in_memory(model, tools=tools())
        await one_run(loop, replace(SPEC, connector_sets=(NOTES,)))
        loaded, unknown = results(await loop.events(SESSION))
        assert loaded["is_error"] is False
        assert unknown["harness"] == "unknown_tool"

    asyncio.run(scenario())


def test_opening_an_open_account_describes_its_tools_again() -> None:
    async def scenario() -> None:
        # A summary may have taken the place of the answer that did.
        model = ModelByRequest(
            calls_then_ends((opening("call_1", "notes"), opening("call_2", "notes")))
        )
        loop = in_memory(model, tools=tools())
        await one_run(loop, replace(SPEC, connector_sets=(NOTES,)))
        first, again = results(await loop.events(SESSION))
        assert again["text"] == first["text"] == NOTES_OPEN + UNSEEN

    asyncio.run(scenario())


class Killed(Exception):
    """The process ends here: nothing after this append is saved."""


class KilledAtFirstResult:
    """A log that ends the process at its first save of a tool's result."""

    def __init__(self, inner: EventLog) -> None:
        self.inner = inner
        self.killed = False

    async def append(
        self, session_id: str, events: Sequence[NewEvent], expected_seq: int
    ) -> int | Failure:
        if not self.killed and any(made.type == "tool_result" for made in events):
            self.killed = True
            raise Killed
        return await self.inner.append(session_id, events, expected_seq)

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        return await self.inner.read(session_id, after_seq)

    async def sessions(
        self, state: SessionState | None
    ) -> tuple[SessionInfo, ...] | Failure:
        return await self.inner.sessions(state)

    async def tail(self, after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        return await self.inner.tail(after_pos, limit)

    async def head(self) -> int | Failure:
        return await self.inner.head()

    async def session_of_run(self, run_id: str) -> str | None | Failure:
        return await self.inner.session_of_run(run_id)


def test_a_load_cut_off_by_a_kill_is_answered_once_on_the_next_start() -> None:
    async def scenario() -> None:
        model = ModelByRequest(
            calls_then_ends((opening("call_1", "notes"),), (find("call_2"),))
        )
        loop = in_memory(model, tools=tools())
        inner = loop.log
        loop.log = KilledAtFirstResult(inner)
        accepted = await loop.inbox.accept(inbound("n1", "Find my made-up note."))
        assert not isinstance(accepted, str)
        with pytest.raises(Killed):
            await run_turn(SESSION, GRANTED, loop.deps)
        saved = [event.type for event in await loop.events(SESSION)]
        assert saved[-1] == "tool_intent" and "tool_result" not in saved
        # A new process on the same stores runs the read again.
        loop.log, loop.running = inner, RunningSessions()
        await run_turn(SESSION, GRANTED, loop.deps)
        loaded, found = results(await loop.events(SESSION))
        assert loaded["text"] == NOTES_OPEN + UNSEEN
        assert found["text"] == "A made-up answer."

    asyncio.run(scenario())


def test_the_wrapper_lists_the_openings_beside_the_provider_s_tools() -> None:
    wrapped = WithOpenings(tools(), GRANTED, (), tools().list_tools())
    assert [entry.spec.name for entry in wrapped.list_tools()] == [
        "files__delete",
        "files__get",
        "note",
        "notes__find",
        "open_files",
        "open_notes",
    ]


def test_an_opening_cut_off_by_a_kill_does_not_run_once_its_account_is_gone() -> None:
    async def scenario() -> None:
        model = ModelByRequest(calls_then_ends((opening("call_1", "notes"),)))
        loop = in_memory(model, tools=tools())
        inner = loop.log
        loop.log = KilledAtFirstResult(inner)
        accepted = await loop.inbox.accept(inbound("n1", "Find my made-up note."))
        assert not isinstance(accepted, str)
        with pytest.raises(Killed):
            await run_turn(SESSION, GRANTED, loop.deps)
        loop.log, loop.running = inner, RunningSessions()
        # The new start has only the other account.
        await run_turn(SESSION, replace(GRANTED, connector_sets=(FILES,)), loop.deps)
        [refused] = results(await loop.events(SESSION))
        assert refused["is_error"] is True
        assert refused["harness"] == "interrupted"

    asyncio.run(scenario())


def test_a_model_s_limit_leaves_room_for_its_own_output_not_the_run_s_cap() -> None:
    # The run's cap is for the large model. The small one is asked for no
    # more than its own 1,000, so it holds what a 25,000 cap would not.
    large = NamedModel(
        "made-up-large", replace(PROFILE, window=200_000, max_output=25_000), PRICES
    )
    small = NamedModel(
        "made-up-small", replace(PROFILE, window=30_000, max_output=1_000), PRICES
    )
    spec = replace(
        GRANTED,
        model_max_output=25_000,
        models=(*GRANTED.models, large, small),
        routes=(
            *GRANTED.routes,
            Route("small", "always", ("made-up-small", "made-up-large")),
        ),
    )
    listed = tools("x" * 8_000).list_tools()
    assert not open_answer("notes", spec, asking("made-up-small"), listed).is_error


def test_an_opening_s_target_names_its_account() -> None:
    wrapped = WithOpenings(tools(), GRANTED, (), tools().list_tools())
    assert wrapped.target("open_notes", {}) == "Notes"
    assert wrapped.target("note", {}) == tools().target("note", {})


def test_every_set_of_the_servers_is_granted_with_all_its_rows(
    tmp_path: Path,
) -> None:
    notes = approved(mapping(tmp_path), TOOLS)
    assert isinstance(notes, ConnectorServer)
    add, listing = notes.rows[1], notes.rows[0]
    # A second server, whose rows are split into two sets.
    split = replace(
        notes,
        name="aa",
        service="aa",
        sets=(ConnectorSet("aa.write", "Write."), ConnectorSet("aa", "Read.")),
        rows=(
            replace(add, model_name="aa__add", set_name="aa.write"),
            replace(listing, model_name="aa__list", set_name="aa"),
            replace(listing, model_name="aa__find", set_name="aa"),
        ),
    )
    assert granted_sets(
        (notes, split), {"notes": MINE}, {"notes": "list_notes"}, {}
    ) == (
        GrantedSet("aa", "Read.", ("aa__find", "aa__list")),
        GrantedSet("aa.write", "Write.", ("aa__add",), always_ask=("aa__add",)),
        GrantedSet(
            "notes",
            "Read your notes, and add ones that nobody else sees.",
            ("notes__add_note", "notes__list_notes"),
            MINE,
            "notes__list_notes",
            always_ask=("notes__add_note",),
        ),
    )
    assert granted_sets((), {}, {}, {}) == ()


SMALL = NamedModel("made-up-small", replace(PROFILE, window=30_000), PRICES)
# A chat whose settings have a small model beside the large one.
WITH_SMALL = replace(
    GRANTED,
    models=(*GRANTED.models, SMALL),
    routes=(Route("small", "private", ("made-up-small",)), *GRANTED.routes),
)


def test_an_account_is_held_to_the_model_that_asks_and_to_no_other() -> None:
    listed = tools("x" * 40_000).list_tools()
    assert not open_answer("notes", WITH_SMALL, asking(), listed).is_error
    # The same chat, now on the small model.
    moved = [*asking(), *asking("made-up-small")]
    refused = open_answer("notes", WITH_SMALL, moved, listed)
    assert refused.is_error and refused.effect == "none"
    assert "made-up-small can hold" in refused.text
    # And back on the large one.
    back = [*moved, *asking()]
    assert not open_answer("notes", WITH_SMALL, back, listed).is_error


def test_a_model_s_own_count_decides_and_not_the_rate_for_text_not_counted() -> None:
    # 40,000 bytes are 20,000 tokens at the settings' rate, and this model
    # was counted at four bytes a token.
    listed = tools("x" * 40_000).list_tools()
    small = NamedModel("made-up-small", replace(PROFILE, window=35_000), PRICES)
    spec = replace(WITH_SMALL, models=(*GRANTED.models, small))
    assert open_answer("notes", spec, asking("made-up-small"), listed).is_error
    counted = asking("made-up-small", 8_000, 2_000)
    assert not open_answer("notes", spec, counted, listed).is_error
    # Another model's count says nothing of this one's.
    other = [*asking("made-up", 8_000, 2_000), *asking("made-up-small")]
    assert open_answer("notes", spec, other, listed).is_error


def test_a_chat_moved_to_a_model_its_accounts_do_not_fit_goes_on() -> None:
    # Each account's tools fit the small model, and the two together do not.
    provider = ScriptedTools(
        [
            ScriptedTool(ToolSpec("notes__find", "x" * 25_000, SCHEMA), answered),
            ScriptedTool(ToolSpec("files__get", "x" * 25_000, SCHEMA), answered),
        ]
    )
    both = calls_then_ends((opening("call_1", "notes"),), (opening("call_2", "files"),))
    again = calls_then_ends((opening("call_3", "notes"),))

    def after_the_summary(request: ModelRequest) -> ScriptedReply | ScriptedBreak:
        # A summary is asked for with no tools.
        if not request.tools:
            return ScriptedReply((TextPart("The accounts were opened."),), "end")
        return again(request)

    async def scenario() -> None:
        loop = in_memory(ModelByRequest(both), tools=provider)
        await one_run(loop, GRANTED)
        opened = [each["is_error"] for each in results(await loop.events(SESSION))]
        assert opened == [False, False]
        small = ModelByRequest(after_the_summary)
        moved = replace(WITH_SMALL, routes=(Route("chat", "always", (SMALL.name,)),))
        deps = replace(loop.deps, models={**loop.deps.models, SMALL.name: small})
        accepted = await loop.inbox.accept(inbound("n2", "Look in my notes again."))
        assert not isinstance(accepted, str)
        ended = await run_turn(SESSION, moved, deps)
        assert isinstance(ended, TurnEnd) and ended.reason == "done"
        *_, reopened = results(await loop.events(SESSION))
        assert reopened["is_error"] is False

    asyncio.run(scenario())


def test_an_account_opened_before_the_summary_takes_no_room() -> None:
    found = ScriptedTool(ToolSpec("notes__find", "x" * 60_000, SCHEMA), answered)
    got = ScriptedTool(ToolSpec("files__get", "x" * 60_000, SCHEMA), answered)
    listed = ScriptedTools([found, got]).list_tools()
    events = [
        *asking(),
        reply_event(2, opening("call_1", "files")),
        result_event(3, "call_1", False),
    ]
    assert open_answer("notes", GRANTED, events, listed).is_error
    summary = reply_payload((TextPart("Files was opened."),), "end", None, None, None)
    after = [*events, event(5, "compaction", {**summary, "cut": 4})]
    assert not open_answer("notes", GRANTED, after, listed).is_error


def test_a_refusal_offers_a_new_chat_only_where_one_would_open_the_account() -> None:
    again = "It can still be opened in a new chat."
    alone = tools("x" * 120_000).list_tools()
    too_large = open_answer("notes", GRANTED, asking(), alone)
    assert too_large.is_error and again not in too_large.text
    # Each fits alone, and the two together do not.
    found = ScriptedTool(ToolSpec("notes__find", "x" * 60_000, SCHEMA), answered)
    got = ScriptedTool(ToolSpec("files__get", "x" * 60_000, SCHEMA), answered)
    both = ScriptedTools([found, got]).list_tools()
    files_open = [
        *asking(),
        reply_event(8, opening("call_1", "files")),
        result_event(9, "call_1", False),
    ]
    beside = open_answer("notes", GRANTED, files_open, both)
    assert beside.is_error and beside.text.endswith(again)


def test_an_opening_counts_every_set_of_the_account() -> None:
    # Each set fits a half of 100,000 tokens alone, and the two together do not.
    found = ScriptedTool(ToolSpec("notes__find", "x" * 60_000, SCHEMA), answered)
    added = ScriptedTool(ToolSpec("notes__add", "x" * 60_000, SCHEMA), answered)
    listed = ScriptedTools([found, added]).list_tools()
    more = GrantedSet("notes.write", "Add a note.", ("notes__add",))
    alone = replace(SPEC, connector_sets=(NOTES,))
    both = replace(SPEC, connector_sets=(NOTES, more))
    assert open_answer("notes", alone, asking(), listed).is_error is False
    assert open_answer("notes", both, asking(), listed).is_error is True


def test_a_narrowed_grant_keeps_only_the_named_tools_and_their_sets() -> None:
    both = GrantedSet("notes.all", "All made-up notes.", ("notes__add", "notes__find"))
    narrowed = narrowed_sets((FILES, both), ("notes__find", "mail__read"))
    assert narrowed == (
        GrantedSet("notes.all", "All made-up notes.", ("notes__find",)),
    )
    assert narrowed_sets((FILES, both), ()) == ()


def test_a_connector_tool_s_server_is_the_part_before_two_underscores() -> None:
    assert server_of("notes__find") == "notes"
    assert server_of("notes__find__again") == "notes"


def test_a_run_with_sets_loaded_from_the_start_begins_as_having_read_outside_text() -> (
    None
):
    async def scenario() -> None:
        model = ModelByRequest(calls_then_ends())
        loop = in_memory(model, tools=tools())
        await one_run(loop, replace(GRANTED, preloaded_sets=("notes.read",)))
        [started] = [e for e in await loop.events(SESSION) if e.type == RUN_STARTED]
        assert started.payload["preloaded_sets"] == ["notes.read"]
        assert holds_outside_text(started)
        # A run that loads nothing at its start keeps the start it had.
        plain = in_memory(ModelByRequest(calls_then_ends()), tools=tools())
        await one_run(plain, GRANTED)
        [start] = [e for e in await plain.events(SESSION) if e.type == RUN_STARTED]
        assert "preloaded_sets" not in start.payload
        assert not holds_outside_text(start)

    asyncio.run(scenario())


def test_an_account_is_named_by_you_only_beside_others_of_its_app() -> None:
    first = GrantedSet(
        "mail", "Mail.", ("mail__read",), Account("mail", "mail", "Mail", "Home")
    )
    second = GrantedSet(
        "mail2", "Mail.", ("mail2__read",), Account("mail2", "mail", "Mail", "Work")
    )
    assert named_account((first, second), "mail2") == "Mail: Work"
    assert named_account((first,), "mail") == "mail"
    assert named_account((first,), "notes") == "notes"
