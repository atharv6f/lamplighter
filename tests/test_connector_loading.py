"""A run lists a connector tool only when it is granted and its set is loaded."""

import asyncio
import re
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest

from lamplighter.adapters import ScriptedReply, ScriptedTool, ScriptedTools
from lamplighter.core import NamedModel, Route, RunningSessions, RunSpec, run_turn
from lamplighter.core.connector_grant import (
    GrantedSet,
    granted_sets,
    is_connector_name,
    loaded_before_reply,
    loaded_sets,
    narrowed_sets,
    offered_entries,
    server_of,
)
from lamplighter.core.harness_texts import ABOUT_LAMPLIGHTER
from lamplighter.core.load_tools import (
    LOAD_TOOLS,
    WithLoadTools,
    load_answer,
    run_entries,
    sets_too_large,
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
    ToolEntry,
    ToolResult,
    ToolSpec,
    to_plain,
)
from tests.loop_kit import Loop, in_memory
from tests.model_by_request import Choose, ModelByRequest, assistant_turns
from tests.model_samples import PROFILE
from tests.run_history import PRICES, SESSION, SPEC, inbound
from tests.test_connector_approval import TOOLS, approved, mapping
from tests.test_memory_tools import MEMORY

SCHEMA: JsonObject = {"type": "object", "properties": {}}
NOTES = GrantedSet("notes.read", "Read made-up notes.", ("notes__find",))
FILES = GrantedSet("files.read", "Read made-up files.", ("files__get",))
GRANTED = replace(SPEC, connector_sets=(FILES, NOTES))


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


def load(call_id: str, set_name: str) -> ToolCallPart:
    return ToolCallPart(call_id, LOAD_TOOLS, {"set": set_name})


def find(call_id: str) -> ToolCallPart:
    return ToolCallPart(call_id, "notes__find", {})


async def one_run(loop: Loop, spec: RunSpec, native_id: str = "n1") -> None:
    accepted = await loop.inbox.accept(inbound(native_id, "Find my made-up note."))
    assert not isinstance(accepted, str)
    await run_turn(SESSION, spec, loop.deps)


def results(events: tuple[Event, ...]) -> list[JsonObject]:
    return [dict(event.payload) for event in events if event.type == "tool_result"]


def listed_names(request: ModelRequest) -> list[str]:
    return [tool.name for tool in request.tools]


def test_a_tool_of_a_set_not_loaded_is_unknown_and_load_tools_is_listed() -> None:
    async def scenario() -> None:
        model = ModelByRequest(calls_then_ends((find("call_1"),)))
        loop = in_memory(model, tools=tools())
        await one_run(loop, GRANTED)
        assert listed_names(model.requests[0]) == [LOAD_TOOLS, "note"]
        [result] = results(await loop.events(SESSION))
        assert result["harness"] == "unknown_tool" and result["is_error"] is True

    asyncio.run(scenario())


def test_a_load_lists_the_set_s_granted_tools_from_the_next_request() -> None:
    async def scenario() -> None:
        model = ModelByRequest(
            calls_then_ends((load("call_1", "notes.read"),), (find("call_1"),))
        )
        loop = in_memory(model, tools=tools())
        await one_run(loop, GRANTED)
        loaded, found = results(await loop.events(SESSION))
        assert loaded["text"] == "Loaded notes.read: notes__find."
        assert loaded["is_error"] is False
        # The descriptions it brings are the server's words, not yours.
        assert loaded["tainted"] is True
        assert found["text"] == "A made-up answer."
        # files.read is still to load, so load_tools stays listed.
        assert listed_names(model.requests[1]) == [LOAD_TOOLS, "note", "notes__find"]
        # A tool of no granted set is never listed, whatever is loaded.
        assert all("files__delete" not in listed_names(r) for r in model.requests)

    asyncio.run(scenario())


def test_with_every_set_loaded_load_tools_is_not_listed() -> None:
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
        model = ModelByRequest(calls_then_ends((load("call_1", "notes.read"),)))
        loop = in_memory(model, tools=tools())
        await one_run(loop, GRANTED)
        first_run = len(model.requests)
        await one_run(loop, GRANTED, "n2")
        assert "notes__find" in listed_names(model.requests[first_run])

    asyncio.run(scenario())


def test_a_set_loaded_already_says_so_and_is_no_error() -> None:
    async def scenario() -> None:
        model = ModelByRequest(
            calls_then_ends(
                (load("call_1", "notes.read"),), (load("call_1", "notes.read"),)
            )
        )
        loop = in_memory(model, tools=tools())
        await one_run(loop, GRANTED)
        _, again = results(await loop.events(SESSION))
        assert again["text"] == "notes.read is already loaded."
        assert again["is_error"] is False

    asyncio.run(scenario())


def test_a_set_too_large_for_a_model_s_limit_is_not_loaded() -> None:
    async def scenario() -> None:
        # 60,000 bytes at 2 a token is 30,000 tokens: four times that is
        # over the made-up model's limit of 100,000.
        model = ModelByRequest(
            calls_then_ends((load("call_1", "notes.read"),), (find("call_2"),))
        )
        loop = in_memory(model, tools=tools("x" * 60_000))
        await one_run(loop, GRANTED)
        refused, unknown = results(await loop.events(SESSION))
        assert refused["is_error"] is True
        assert str(refused["text"]).startswith(
            "Not loaded: with notes.read the tools and the system texts would take"
            " about "
        )
        assert str(refused["text"]).endswith(
            "and made-up can hold 100000, which needs four times that. A smaller"
            " set may still load here, and this one in a new chat."
        )
        assert unknown["harness"] == "unknown_tool"
        assert "notes__find" not in listed_names(model.requests[1])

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


def result_event(seq: int, call_id: str, is_error: bool) -> Event:
    return event(seq, "tool_result", {"call_id": call_id, "is_error": is_error})


def test_a_set_is_loaded_only_by_a_result_that_is_no_error() -> None:
    events = [
        reply_event(1, load("call_1", "notes.read"), load("call_2", "files.read")),
        result_event(2, "call_1", False),
        result_event(3, "call_2", True),
    ]
    assert loaded_sets((), events) == frozenset({"notes.read"})
    assert loaded_sets(("files.read",), events) == frozenset(
        {"files.read", "notes.read"}
    )


def test_a_result_is_matched_to_the_calls_of_the_reply_before_it() -> None:
    # Call ids are unique only inside one reply: the second reply's
    # call_1 is another call, so its result loads nothing.
    events = [
        reply_event(1, load("call_1", "notes.read")),
        result_event(2, "call_1", True),
        reply_event(3, find("call_1")),
        result_event(4, "call_1", False),
    ]
    assert loaded_sets((), events) == frozenset()


def test_a_kill_before_the_result_gives_the_same_answer_again() -> None:
    # The intent is saved and the result is not: the answer is worked out
    # from the events before it, so the call run again says the same.
    events = [reply_event(1, load("call_1", "notes.read"))]
    listed = tools().list_tools()
    first = load_answer("notes.read", GRANTED, events, listed)
    intent = event(2, "tool_intent", {"call_id": "call_1", "name": LOAD_TOOLS})
    assert load_answer("notes.read", GRANTED, [*events, intent], listed) == first
    assert first == ToolResult("Loaded notes.read: notes__find.", False, "none")


def test_only_a_name_with_two_underscores_is_a_connector_tool_s() -> None:
    assert is_connector_name("notes__find")
    assert not is_connector_name("note") and not is_connector_name("load_skill")
    listed = tools().list_tools()
    kept = offered_entries(listed, (NOTES,), frozenset({"notes.read"}))
    assert [entry.spec.name for entry in kept] == ["note", "notes__find"]


def test_load_tools_is_a_read_naming_each_granted_set() -> None:
    entries = run_entries(tools().list_tools(), GRANTED, frozenset())
    entry = next(entry for entry in entries if entry.spec.name == LOAD_TOOLS)
    assert entry.action_class == "read"
    assert not (entry.outward or entry.seen_by_others)
    # A load brings the server's own descriptions into the prompt.
    assert entry.taints
    lines = entry.spec.description.splitlines()
    assert lines[1:] == [
        "- files.read: Read made-up files. (1 tools)",
        "- notes.read: Read made-up notes. (1 tools)",
    ]
    assert entry.spec.arguments_schema == {
        "type": "object",
        "properties": {"set": {"type": "string", "enum": ["files.read", "notes.read"]}},
        "required": ["set"],
        "additionalProperties": False,
    }


def test_the_session_s_memory_index_counts_in_the_size() -> None:
    # The set alone fits, and with a large memory index the front does not.
    snapshot = event(1, "memory_snapshot", {"text": "x" * 60_000})
    listed = tools().list_tools()
    with_memory = replace(GRANTED, memory=MEMORY)
    assert not load_answer("notes.read", with_memory, [], listed).is_error
    assert load_answer("notes.read", with_memory, [snapshot], listed).is_error


def test_the_line_of_tools_lacked_counts_in_the_size() -> None:
    # The same bytes of system text, once as the facts, which a request
    # follows with the line of the tools they name that it lacks.
    def size(texts: tuple[str, ...]) -> int:
        spec = replace(GRANTED, system_texts=texts)
        refused = load_answer("notes.read", spec, [], tools("x" * 60_000).list_tools())
        found = re.search(r"would take about (\d+) tokens", refused.text)
        assert found is not None, refused.text
        return int(found.group(1))

    plain = size(("x" * len(ABOUT_LAMPLIGHTER.encode("utf-8")),))
    assert size((ABOUT_LAMPLIGHTER,)) > plain


def test_two_calls_of_one_id_in_a_reply_are_kept_apart() -> None:
    # Two calls of one reply may share an id: each result belongs to the
    # first such call with none yet, as the run's view has it.
    note = ToolCallPart("call_1", "note", {})
    refused_then_noted = [
        reply_event(1, load("call_1", "notes.read"), note),
        result_event(2, "call_1", True),
        result_event(3, "call_1", False),
    ]
    assert loaded_sets((), refused_then_noted) == frozenset()
    loaded_then_refused = [
        reply_event(1, load("call_1", "files.read"), load("call_1", "notes.read")),
        result_event(2, "call_1", False),
        result_event(3, "call_1", True),
    ]
    assert loaded_sets((), loaded_then_refused) == frozenset({"files.read"})


def test_a_reply_that_is_not_whole_leaves_the_calls_of_the_one_before() -> None:
    cut = Reply(
        Message("assistant", ()),
        None,
        StopEvent(reason="end", provider_reason="end", model_reported=None, skipped=0),
    )
    events = [
        reply_event(1, load("call_1", "notes.read")),
        event(2, "model_response", cast(JsonObject, to_plain(cut))),
        result_event(3, "call_1", False),
    ]
    assert loaded_sets((), events) == frozenset({"notes.read"})
    # The reply that is not whole is not the newest reply either.
    assert loaded_before_reply((), events) == frozenset()


def test_the_sets_before_the_newest_reply_leave_out_what_it_loaded() -> None:
    events = [
        reply_event(1, load("call_1", "notes.read")),
        result_event(2, "call_1", False),
        reply_event(3, load("call_1", "files.read")),
        result_event(4, "call_1", False),
    ]
    assert loaded_before_reply(("x.y",), events) == frozenset({"x.y", "notes.read"})
    assert loaded_sets(("x.y",), events) == frozenset(
        {"x.y", "notes.read", "files.read"}
    )


def test_a_reply_s_calls_are_checked_against_the_list_its_request_had() -> None:
    async def scenario() -> None:
        # The connector tool is called in the reply that loads its set, so
        # the model never saw its schema: it is an unknown tool.
        model = ModelByRequest(
            calls_then_ends((load("call_1", "notes.read"), find("call_2")))
        )
        loop = in_memory(model, tools=tools())
        await one_run(loop, replace(SPEC, connector_sets=(NOTES,)))
        loaded, unknown = results(await loop.events(SESSION))
        assert loaded["is_error"] is False
        assert unknown["harness"] == "unknown_tool"
        # It names the tools the reply could see, not those it loaded.
        assert unknown["text"] == (
            "There is no tool named notes__find. The tools are: load_tools, note."
        )
        assert "notes__find" in listed_names(model.requests[1])

    asyncio.run(scenario())


def test_a_second_load_in_one_reply_is_answered_and_not_unknown() -> None:
    async def scenario() -> None:
        # Once the only set is loaded, load_tools leaves the next list, but
        # the reply that called it twice still had it.
        model = ModelByRequest(
            calls_then_ends(
                (load("call_1", "notes.read"), load("call_2", "notes.read"))
            )
        )
        loop = in_memory(model, tools=tools())
        await one_run(loop, replace(SPEC, connector_sets=(NOTES,)))
        _, again = results(await loop.events(SESSION))
        assert again["text"] == "notes.read is already loaded."
        assert LOAD_TOOLS not in listed_names(model.requests[1])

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


def test_a_load_cut_off_by_a_kill_is_answered_once_on_the_next_start() -> None:
    async def scenario() -> None:
        model = ModelByRequest(
            calls_then_ends((load("call_1", "notes.read"),), (find("call_2"),))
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
        assert loaded["text"] == "Loaded notes.read: notes__find."
        assert found["text"] == "A made-up answer."

    asyncio.run(scenario())


def test_the_wrapper_lists_load_tools_beside_the_provider_s_tools() -> None:
    wrapped = WithLoadTools(tools(), GRANTED, (), tools().list_tools())
    assert [entry.spec.name for entry in wrapped.list_tools()] == [
        "files__delete",
        "files__get",
        LOAD_TOOLS,
        "note",
        "notes__find",
    ]


def test_a_load_run_again_under_settings_that_no_longer_grant_its_set_is_an_error() -> (
    None
):
    async def scenario() -> None:
        model = ModelByRequest(calls_then_ends((load("call_1", "notes.read"),)))
        loop = in_memory(model, tools=tools())
        inner = loop.log
        loop.log = KilledAtFirstResult(inner)
        accepted = await loop.inbox.accept(inbound("n1", "Find my made-up note."))
        assert not isinstance(accepted, str)
        with pytest.raises(Killed):
            await run_turn(SESSION, GRANTED, loop.deps)
        loop.log, loop.running = inner, RunningSessions()
        # The new start grants only the other set.
        await run_turn(SESSION, replace(GRANTED, connector_sets=(FILES,)), loop.deps)
        [refused] = results(await loop.events(SESSION))
        assert refused["is_error"] is True
        assert refused["text"] == "notes.read is not a set of this chat."

    asyncio.run(scenario())


def test_a_set_too_large_for_any_ladder_s_model_is_not_loaded() -> None:
    # The first ladder's model holds it, the second's does not.
    small = NamedModel("made-up-small", replace(PROFILE, window=12_000), PRICES)
    spec = replace(
        GRANTED,
        models=(*GRANTED.models, small),
        routes=(*GRANTED.routes, Route("small", "always", ("made-up-small",))),
    )
    listed = tools("x" * 8_000).list_tools()
    assert not load_answer("notes.read", GRANTED, [], listed).is_error
    refused = load_answer("notes.read", spec, [], listed)
    assert refused.is_error and "made-up-small can hold" in refused.text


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
    assert not load_answer("notes.read", spec, [], listed).is_error


def test_a_load_s_target_names_its_set() -> None:
    wrapped = WithLoadTools(tools(), GRANTED, (), tools().list_tools())
    assert wrapped.target(LOAD_TOOLS, {"set": "notes.read"}) == "load_tools/notes.read"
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
        sets=(ConnectorSet("aa.write", "Write."), ConnectorSet("aa", "Read.")),
        rows=(
            replace(add, model_name="aa__add", set_name="aa.write"),
            replace(listing, model_name="aa__list", set_name="aa"),
            replace(listing, model_name="aa__find", set_name="aa"),
        ),
    )
    assert granted_sets((notes, split)) == (
        GrantedSet("aa", "Read.", ("aa__find", "aa__list")),
        GrantedSet("aa.write", "Write.", ("aa__add",)),
        GrantedSet(
            "notes",
            "Read your notes, and add ones that nobody else sees.",
            ("notes__add_note", "notes__list_notes"),
        ),
    )
    assert granted_sets(()) == ()


def test_a_set_too_large_to_load_alone_is_named_at_start() -> None:
    listed = tools("x" * 60_000).list_tools()
    assert sets_too_large(GRANTED, listed) == {
        "notes.read": (
            "The set notes.read is left out: with it the tools and the system"
            f" texts would take about {front_size('notes.read', listed)} tokens,"
            " and made-up can hold 100000, which needs four times that."
        )
    }
    assert sets_too_large(GRANTED, tools().list_tools()) == {}
    assert sets_too_large(SPEC, listed) == {}


def front_size(set_name: str, listed: Sequence[ToolEntry]) -> int:
    """Give the size the refusal of a load names, from its text."""
    text = load_answer(set_name, GRANTED, [], listed).text
    return int(text.split("take about ")[1].split(" tokens")[0])


def test_the_start_check_keeps_room_for_the_largest_memory_index() -> None:
    # About 23,000 tokens of tools fit a quarter of 100,000 alone, and not
    # with an index of 5,000 more.
    listed = tools("x" * 46_000).list_tools()
    assert sets_too_large(GRANTED, listed) == {}
    memory = replace(MEMORY, max_index_tokens=5_000)
    too_large = sets_too_large(replace(GRANTED, memory=memory), listed)
    assert list(too_large) == ["notes.read"]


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
