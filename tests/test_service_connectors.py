"""A service chat gets your connectors: one held back is a notice, and all close."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.adapters import FakeSecrets, ScriptedReply, ScriptedTool, ScriptedTools
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.app.chat import Connectors, Tooling
from lamplighter.app.held_back import HeldBackNotices
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.app.main import service_parts
from lamplighter.app.service import run_service
from lamplighter.core import GrantedSet
from lamplighter.ports import (
    BlobStore,
    JsonObject,
    ModelRequest,
    TextPart,
    ToolCallPart,
    ToolResult,
    ToolSpec,
)
from tests.fake_clock import FakeClock
from tests.model_by_request import ModelByRequest, assistant_turns, model_set
from tests.redaction_kit import NO_SECRETS
from tests.service_kit import (
    Served,
    ended,
    sent_starting,
    served,
    stop_politely,
    until_in_time,
)
from tests.test_chat_connectors import closed, with_folders
from tests.test_connector_approval import copy_text

NOTES = GrantedSet("notes", "Made-up notes.", ("notes__find",))
SCHEMA: JsonObject = {"type": "object", "properties": {}}
HELD_BACK = (
    "notes changed its tools since you approved them, so it is held back until"
    " you review it: lamplighter connectors review notes"
)


def loads_then_finds(request: ModelRequest) -> ScriptedReply:
    turn = assistant_turns(request)
    if turn == 0:
        load = ToolCallPart("c1", "load_tools", {"set": "notes"})
        return ScriptedReply((load,), "tool_calls")
    if turn == 1:
        return ScriptedReply((ToolCallPart("c2", "notes__find", {}),), "tool_calls")
    return ScriptedReply((TextPart("Answer 1."),), "end")


def with_notes(
    made: Served, notices: HeldBackNotices, closed: list[str], description: str
) -> None:
    """Give the service's chats a made-up connector whose call holds it back."""

    async def find(arguments: JsonObject) -> ToolResult:
        del arguments
        notices.say("notes", HELD_BACK)
        return ToolResult("A made-up refusal.", True, "none")

    async def close() -> None:
        closed.append("closed")

    connector = ScriptedTools(
        [ScriptedTool(ToolSpec("notes__find", description, SCHEMA), find)]
    )
    plain = made.parts.tooling

    def tooling(blobs: BlobStore) -> Tooling:
        base = plain(blobs)
        return dataclasses.replace(
            base,
            tools=JoinedTools(base.tools, connector),
            connectors=Connectors((NOTES,), ("A made-up line.",), close, notices),
        )

    made.parts = dataclasses.replace(made.parts, tooling=tooling)


async def answered_then_stopped(made: Served) -> int:
    running = asyncio.ensure_future(run_service(made.config, made.parts))
    made.api.message("Find my made-up note.")
    # Two sends to Telegram are a second apart, and a notice may go first.
    await until_in_time(
        lambda: bool(sent_starting(made.api, "Answer 1.")), made.clock, "answer"
    )
    stop_politely()
    return await ended(running)


def test_a_server_held_back_is_a_notice_and_the_servers_close_at_the_stop(
    short_tmp: Path,
) -> None:
    made = served(short_tmp, loads_then_finds)
    notices, closed = HeldBackNotices(), list[str]()
    with_notes(made, notices, closed, "Find a made-up note.")
    assert asyncio.run(answered_then_stopped(made)) == 0
    assert sent_starting(made.api, HELD_BACK) == [f"{HELD_BACK}."]
    assert closed == ["closed"]


def test_a_set_too_large_to_load_is_never_offered_to_a_service_chat(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    with_notes(made, HeldBackNotices(), [], "x" * 60_000)
    assert asyncio.run(answered_then_stopped(made)) == 0
    [request] = made.model.requests
    names = [tool.name for tool in request.tools]
    assert "load_tools" not in names and "notes__find" not in names


def test_main_gives_the_service_s_chats_your_reviewed_servers(tmp_path: Path) -> None:
    config = with_folders(tmp_path, copy_text())
    Path(config.tools.work_dir).mkdir(parents=True)
    models = model_set(config, ModelByRequest(answers_once, FakeClock()))
    built = service_parts(
        config, models, FakeSecrets({}), None, None, NO_SECRETS, FakeClock()
    )
    blobs = InMemoryBlobStore(10)
    tooling, private = built.tooling(blobs), built.private_tooling(blobs)
    assert "notes__list_notes" in [e.spec.name for e in tooling.tools.list_tools()]
    assert tooling.connectors.sets != ()
    # A private chat of the service is built without them.
    assert not any("__" in e.spec.name for e in private.tools.list_tools())
    assert private.connectors.sets == ()
    asyncio.run(closed(tooling))


def answers_once(request: ModelRequest) -> ScriptedReply:
    return ScriptedReply((TextPart("Answer 1."),), "end")
