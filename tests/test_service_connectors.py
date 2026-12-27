"""A service chat gets your connectors: one held back is a notice, and all close."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.adapters import FakeSecrets, ScriptedReply, ScriptedTool, ScriptedTools
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.app.account_rows import rows_path
from lamplighter.app.chat import Connectors, Tooling
from lamplighter.app.config import Config
from lamplighter.app.connector_file import mapping_path
from lamplighter.app.held_back import HeldBackNotices
from lamplighter.app.job_ticker import JOBS_FILE
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.app.main import connector_rows, service_parts
from lamplighter.app.model_keys import held_keys
from lamplighter.app.service import CLOSE_BOUND_S, run_service
from lamplighter.core import GrantedSet
from lamplighter.ports import (
    BlobStore,
    JsonObject,
    ModelRequest,
    TextPart,
    ToolCallPart,
    ToolResult,
    ToolResultPart,
    ToolSpec,
)
from tests.fake_clock import FakeClock
from tests.model_by_request import assistant_turns
from tests.no_reader import no_reader
from tests.redaction_kit import NO_SECRETS
from tests.saved_notices import notices_in
from tests.service_kit import (
    Served,
    answers,
    ended,
    in_use,
    place_of,
    sent_starting,
    served,
    stop_politely,
    until_in_time,
)
from tests.test_chat_connectors import closed, with_folders
from tests.test_connector_approval import copy_text
from tests.test_connector_file import HTTP_FILE
from tests.test_service_jobs import JOBS, ledger_rows

NOTES = GrantedSet("notes", "Made-up notes.", ("notes__find",))
SCHEMA: JsonObject = {"type": "object", "properties": {}}
HELD_BACK = (
    "notes changed its tools since you approved them, so it is held back until"
    " you review it: lamplighter connectors review notes"
)


def loads_then_finds(request: ModelRequest) -> ScriptedReply:
    turn = assistant_turns(request)
    if turn == 0:
        load = ToolCallPart("c1", "open_notes", {})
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

    def tooling(each: Config, blobs: BlobStore) -> Tooling:
        base = plain(each, blobs)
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
    # Saved first, as a notice that needs you.
    (notice,) = asyncio.run(notices_in(made))
    assert (notice.notice_kind, notice.needs_you) == ("connector", True)
    assert notice.text.text == f"{HELD_BACK}."
    assert closed == ["closed"]


def test_a_small_private_model_takes_no_account_from_the_other_chats(
    short_tmp: Path,
) -> None:
    made = served(short_tmp, loads_then_finds)
    # The private chats' model can't hold the account's tools, about 20,000
    # tokens at the settings' rate. This chat's model can.
    models = tuple(
        dataclasses.replace(
            each, profile=dataclasses.replace(each.profile, window=40_000)
        )
        if each.name == "local"
        else each
        for each in made.config.models
    )
    made.config = dataclasses.replace(made.config, models=models)
    made.parts = dataclasses.replace(
        made.parts, rollout=in_use(made.config), place=place_of(made.config)
    )
    with_notes(made, HeldBackNotices(), [], "x" * 40_000)
    assert asyncio.run(answered_then_stopped(made)) == 0
    first, second, *_ = made.model.requests
    assert "open_notes" in [tool.name for tool in first.tools]
    # The answer to the opening is the last message, with the tools in it.
    [part] = second.messages[-1].parts
    assert isinstance(part, ToolResultPart)
    assert part.is_error is False and "x" * 40_000 in part.text


def test_main_gives_the_service_s_chats_your_reviewed_servers(tmp_path: Path) -> None:
    config = with_folders(tmp_path, copy_text())
    Path(config.tools.work_dir).mkdir(parents=True)
    built = service_parts(
        config,
        place_of(config),
        held_keys(),
        FakeSecrets({}),
        None,
        None,
        NO_SECRETS,
        FakeClock(),
        no_reader,
    )
    blobs = InMemoryBlobStore(10)
    tooling = built.tooling(config, blobs)
    assert "notes__list_notes" in [e.spec.name for e in tooling.tools.list_tools()]
    assert tooling.connectors.sets != ()
    # A job's start asks the broker about the servers that need a sign-in.
    assert tooling.connectors.broker is not None
    assert tooling.connectors.signed_in == frozenset({"notes"})
    # jobs check reads the same rows as the chats get.
    names = {e.spec.name for e in tooling.tools.list_tools() if "__" in e.spec.name}
    assert connector_rows(config) == names
    # Each later config's tools share the first's servers.
    later = built.tooling(config, blobs)
    assert later.connectors.compensator is tooling.connectors.compensator
    asyncio.run(closed(tooling))


def test_a_service_job_runs_with_the_tool_it_names_loaded_from_the_start(
    short_tmp: Path,
) -> None:
    offered: list[list[str]] = []

    def answered(request: ModelRequest) -> ScriptedReply:
        offered.append([spec.name for spec in request.tools])
        return answers(request)

    async def scene(made: Served) -> int:
        named = JOBS + 'connector_tools = ["notes__find"]\n'
        (made.folder / JOBS_FILE).write_text(named)
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until_in_time(lambda: made.model.begun > 0, made.clock, "run the job")
        stop_politely()
        return await ended(running)

    made = served(short_tmp, answered)
    with_notes(made, HeldBackNotices(), [], "Find a made-up note.")
    assert asyncio.run(scene(made)) == 0
    # The service's own connectors reached the job's start, so it ran.
    (row,) = ledger_rows(made.folder)
    assert row.reason != "connector_missing"
    assert "notes__find" in offered[0] and "open_notes" not in offered[0]


def test_a_close_past_its_bound_kills_the_local_programs_and_still_exits_0(
    short_tmp: Path,
) -> None:
    killed: list[str] = []
    stuck = asyncio.Event()

    async def never_closes() -> None:
        await stuck.wait()

    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until_in_time(lambda: made.model.begun > 0, made.clock, "answer")
        stop_politely()
        while not killed and not running.done():
            await made.clock.advance(1.0)
            await asyncio.sleep(0.002)
        return await ended(running)

    made = served(short_tmp)
    plain = made.parts.tooling

    def tooling(each: Config, blobs: BlobStore) -> Tooling:
        return dataclasses.replace(
            plain(each, blobs),
            connectors=Connectors(
                close=never_closes, kill=lambda: killed.append("killed")
            ),
        )

    made.parts = dataclasses.replace(made.parts, tooling=tooling)
    made.api.message("Hello.")
    start = made.clock.seconds
    assert asyncio.run(scene(made)) == 0
    assert killed == ["killed"]
    assert made.clock.seconds - start < 60 + CLOSE_BOUND_S


def test_a_start_puts_your_accounts_right(short_tmp: Path) -> None:
    made = served(short_tmp, loads_then_finds)
    own = short_tmp / "own"
    mapping_path(str(own), "notes").parent.mkdir(parents=True)
    mapping_path(str(own), "notes").write_text(HTTP_FILE)
    context = dataclasses.replace(made.config.context, own_dir=str(own))
    made.config = dataclasses.replace(made.config, context=context)
    with_notes(made, HeldBackNotices(), [], "Find a made-up note.")
    assert asyncio.run(answered_then_stopped(made)) == 0
    # The file put there by hand has its row, so its id is never given again.
    assert '"notes"' in rows_path(made.config.store.dir).read_text()
