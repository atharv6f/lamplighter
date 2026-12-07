"""A chat offers the sets of your reviewed servers, and closes them at its end."""

import asyncio
import dataclasses
import io
import os
import signal
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from lamplighter.adapters import (
    FakeSecrets,
    ScriptedReply,
    ScriptedTool,
    ScriptedTools,
    SystemClock,
)
from lamplighter.adapters.broker.item import bound_values, encoded, item_name
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.mcp.server_link import ServerLink
from lamplighter.adapters.mcp.server_send import ServerSend
from lamplighter.adapters.redacting import Redaction
from lamplighter.app import main as main_module
from lamplighter.app.chat import (
    ChatParts,
    Connectors,
    Tooling,
    chat,
    fitted_spec,
    run_spec,
)
from lamplighter.app.config import Config
from lamplighter.app.connector_approval import copy_path
from lamplighter.app.connector_file import MappingFile, mapping_path, read_mapping
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.app.main import ProcessConnectors, main, undo_parts
from lamplighter.core import GrantedSet, Rule
from lamplighter.core.harness_texts import not_in_this_session
from lamplighter.ports import (
    Clock,
    Failure,
    JsonObject,
    ModelRequest,
    Secret,
    SecretStore,
    ToolCallPart,
    ToolResult,
    ToolSpec,
)
from tests.broker_world import oauth_item
from tests.config_kit import put_in_use
from tests.redaction_kit import keychain_with_key
from tests.run_history import SPEC
from tests.stub_tools import StubTools
from tests.terminal_kit import Screen, typed
from tests.test_chat_command import (
    REVISION,
    SETTINGS,
    answers,
    config_in,
    parts_for,
)
from tests.test_connector_approval import copy_text
from tests.test_connector_file import HTTP_FILE, limits
from tests.test_memory_tools import MEMORY
from tests.tooling_kit import tooling_for

# A scrub that says nothing of what reached it.
QUIET = Redaction((), lambda store, name: None)
NOTES = GrantedSet("notes", "Made-up notes.", ("notes__find",))
SCHEMA: JsonObject = {"type": "object", "properties": {}}


def with_folders(tmp_path: Path, copy: bytes | None) -> Config:
    """Give the chat's settings, with the notes file in your folder and its copy."""
    config = config_in(tmp_path)
    own = tmp_path / "own"
    mapping_path(str(own), "notes").parent.mkdir(parents=True)
    mapping_path(str(own), "notes").write_text(HTTP_FILE)
    if copy is not None:
        copy_path(config.store.dir, "notes").parent.mkdir(parents=True)
        copy_path(config.store.dir, "notes").write_bytes(copy)
    return dataclasses.replace(
        config, context=dataclasses.replace(config.context, own_dir=str(own))
    )


def built(config: Config) -> Tooling:
    plain = tooling_for(config, StubTools(SystemClock()))(InMemoryBlobStore(10))
    return ProcessConnectors(FakeSecrets({}), lambda secret: None).joined(config, plain)


async def closed(tooling: Tooling) -> None:
    await tooling.connectors.close()


def no_chat(*args: object) -> int:
    return 0


def test_a_reviewed_server_s_rows_and_sets_join_the_tools(tmp_path: Path) -> None:
    config = with_folders(tmp_path, copy_text())
    tooling = built(config)
    names = [entry.spec.name for entry in tooling.tools.list_tools()]
    assert {"notes__add_note", "notes__list_notes"} <= set(names)
    assert "wait" in names
    [only] = tooling.connectors.sets
    assert only.tools == ("notes__add_note", "notes__list_notes")
    assert tooling.connectors.left_out == ()
    # Nothing is open before a call, and the end closes the client too.
    asyncio.run(closed(tooling))


def test_the_end_closes_each_link_and_the_client_and_a_kill_kills_each_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    done: list[str] = []

    async def link_closed(link: ServerLink) -> None:
        done.append("link closed")

    async def client_closed(client: httpx.AsyncClient) -> None:
        done.append("client closed")

    monkeypatch.setattr(ServerLink, "close", link_closed)

    def killed(link: ServerLink) -> None:
        done.append("killed")

    monkeypatch.setattr(ServerLink, "kill_now", killed)
    monkeypatch.setattr(httpx.AsyncClient, "aclose", client_closed)
    tooling = built(with_folders(tmp_path, copy_text()))
    tooling.connectors.kill()
    assert done == ["killed"]
    asyncio.run(closed(tooling))
    # The client goes last, after every link that may still use it.
    assert done == ["killed", "link closed", "client closed"]


def test_every_config_s_tools_share_one_set_of_links_closed_by_the_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    done: list[str] = []

    async def link_closed(link: ServerLink) -> None:
        done.append("link closed")

    monkeypatch.setattr(ServerLink, "close", link_closed)
    config = with_folders(tmp_path, copy_text())
    plain = tooling_for(config, StubTools(SystemClock()))
    connectors = ProcessConnectors(FakeSecrets({}), lambda secret: None)
    first = connectors.joined(config, plain(InMemoryBlobStore(10)))
    later = connectors.joined(config, plain(InMemoryBlobStore(10)))
    # One server, one process: a later config is given the same links, so
    # what is held back, and what an undo uses, is the same for both.
    assert later.connectors.held_back is first.connectors.held_back
    assert later.connectors.compensator is first.connectors.compensator
    assert later.connectors.sets == first.connectors.sets
    # Only the first config's tools end the shared sessions.
    asyncio.run(closed(later))
    assert done == []
    asyncio.run(closed(first))
    assert done == ["link closed"]


def test_a_server_not_reviewed_is_left_out_and_said(tmp_path: Path) -> None:
    config = with_folders(tmp_path, None)
    tooling = built(config)
    assert not any("__" in e.spec.name for e in tooling.tools.list_tools())
    assert tooling.connectors.sets == ()
    assert tooling.connectors.left_out == (
        "notes is held back until you review it: lamplighter connectors review notes",
    )


def test_the_spec_holds_the_sets_and_its_id_covers_them(tmp_path: Path) -> None:
    config = with_folders(tmp_path, copy_text())
    tooling = built(config)
    spec = run_spec(config, tooling, REVISION, private=False)
    assert spec.connector_sets == tooling.connectors.sets != ()
    # The same tools with no sets to load: only the sets differ.
    plain = dataclasses.replace(tooling, connectors=Connectors())
    assert run_spec(config, plain, REVISION, False).config_id != spec.config_id
    asyncio.run(closed(tooling))


async def answered(arguments: JsonObject) -> ToolResult:
    del arguments
    return ToolResult("A made-up answer.", False, "none")


def notes_tools(description: str) -> ScriptedTools:
    return ScriptedTools(
        [ScriptedTool(ToolSpec("notes__find", description, SCHEMA), answered)]
    )


def test_a_set_too_large_to_ever_load_is_left_out_with_a_line() -> None:
    spec = dataclasses.replace(SPEC, connector_sets=(NOTES,))
    kept, lines = fitted_spec(spec, notes_tools("Find a made-up note."))
    assert (kept, lines) == (spec, ())
    # 60,000 bytes at 2 a token is more than a quarter of 100,000 tokens.
    left, [line] = fitted_spec(spec, notes_tools("x" * 60_000))
    assert left == dataclasses.replace(spec, connector_sets=())
    assert line.startswith("The set notes is left out: with it the tools")


def test_the_size_counts_your_descriptions_and_the_memory_tools() -> None:
    spec = dataclasses.replace(SPEC, connector_sets=(NOTES,))
    small = notes_tools("Find a made-up note.")
    # Your own description of a tool replaces the server's in the prompt.
    long_find = (("notes__find", "x" * 60_000),)
    described = dataclasses.replace(spec, tool_descriptions=long_find)
    assert fitted_spec(described, small)[0].connector_sets == ()
    # A memory tool is listed only with memory on, and so counted only then.
    long_recall = (("recall", "x" * 60_000),)
    off = dataclasses.replace(spec, tool_descriptions=long_recall)
    assert fitted_spec(off, small)[0].connector_sets == (NOTES,)
    on = dataclasses.replace(off, memory=MEMORY)
    assert fitted_spec(on, small)[0].connector_sets == ()


def test_the_chat_says_what_was_left_out_and_closes_the_servers(
    tmp_path: Path,
) -> None:
    config = config_in(tmp_path)
    keyboard, screen, errors = typed(b"Hello.\n"), Screen(), io.StringIO()
    parts = parts_for(config, keyboard, screen, errors)
    closed: list[str] = []

    async def close() -> None:
        closed.append("closed")

    connectors = Connectors(left_out=("A made-up line.",), close=close)

    def tooling(each: Config, blobs: Any) -> Tooling:
        return dataclasses.replace(parts.tooling(each, blobs), connectors=connectors)

    try:
        code = chat(config, None, dataclasses.replace(parts, tooling=tooling))
    finally:
        keyboard.close()
        keyboard.done()
    assert code == 0
    assert errors.getvalue() == "A made-up line.\n"
    assert "Answer 1." in screen.getvalue()
    assert closed == ["closed"]


def test_a_chat_refused_for_a_rule_still_closes_the_servers(tmp_path: Path) -> None:
    config = config_in(tmp_path)
    typo = Rule(id="typo", decision="deny", tool="shel")
    config = dataclasses.replace(
        config, policy=dataclasses.replace(config.policy, rules=(typo,))
    )
    keyboard, screen, errors = typed(b""), Screen(), io.StringIO()
    parts = parts_for(config, keyboard, screen, errors)
    closed: list[str] = []

    async def close() -> None:
        closed.append("closed")

    def tooling(each: Config, blobs: Any) -> Tooling:
        return dataclasses.replace(
            parts.tooling(each, blobs), connectors=Connectors(close=close)
        )

    try:
        code = chat(config, None, dataclasses.replace(parts, tooling=tooling))
    finally:
        keyboard.close()
        keyboard.done()
    assert code == 1
    assert "shel is not a listed tool" in errors.getvalue()
    assert closed == ["closed"]


def test_a_private_chat_is_built_with_no_connector(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    given: list[tuple[Any, ...]] = []
    handed: list[object] = []
    joined: list[Config] = []
    real, real_connectors = main_module.chat_parts, main_module.ProcessConnectors

    def parts(*args: Any) -> ChatParts:
        given.append(args)
        return real(*args)

    class Spy:
        def __init__(
            self, secrets: SecretStore, on_new_secret: Callable[[Secret], None]
        ) -> None:
            handed.append(on_new_secret)
            self._real = real_connectors(secrets, on_new_secret)

        def joined(self, config: Config, tooling: Tooling) -> Tooling:
            joined.append(config)
            return self._real.joined(config, tooling)

    monkeypatch.setattr(main_module, "chat_parts", parts)
    monkeypatch.setattr(main_module, "ProcessConnectors", Spy)
    monkeypatch.setattr(main_module, "chat", no_chat)
    nothing = (tmp_path / "typed").open("w+")
    monkeypatch.setattr("sys.stdin", nothing)
    settings = tmp_path / "lamplighter.toml"
    settings.write_text(
        SETTINGS.read_text().replace(
            'dir = "~/.lamplighter"', f'dir = "{tmp_path / "store"}"'
        )
    )
    put_in_use(settings)
    try:
        assert main(["--config", str(settings), "chat"], keychain_with_key()) == 0
    finally:
        nothing.close()
    [args] = given
    # Each config's tools are built when a run needs them, here on folders
    # of the test's own. A private chat's are built without the connectors,
    # and the others' with them.
    config, blobs = config_in(tmp_path), InMemoryBlobStore(10)
    Path(config.tools.work_dir).mkdir()
    args[4](config, blobs)
    assert joined == []
    args[3](config, blobs)
    assert joined == [config]
    # Each sign-in the broker reads is added to the chat's own scrub, the
    # one its stores, logs and tracebacks use.
    [on_new_secret] = handed
    assert on_new_secret == args[-1].add


def test_the_chat_never_offers_a_set_too_large_to_load(tmp_path: Path) -> None:
    config = config_in(tmp_path)
    keyboard, screen, errors = typed(b"Hello.\n"), Screen(), io.StringIO()
    offered: list[list[str]] = []

    def choose(request: ModelRequest) -> ScriptedReply:
        offered.append([tool.name for tool in request.tools])
        return answers(request)

    parts = parts_for(config, keyboard, screen, errors, choose)

    def tooling(each: Config, blobs: Any) -> Tooling:
        plain = parts.tooling(each, blobs)
        return dataclasses.replace(
            plain,
            tools=JoinedTools(plain.tools, notes_tools("x" * 60_000)),
            connectors=Connectors(sets=(NOTES,)),
        )

    try:
        code = chat(config, None, dataclasses.replace(parts, tooling=tooling))
    finally:
        keyboard.close()
        keyboard.done()
    assert code == 0
    assert "The set notes is left out: with it the tools" in screen.getvalue()
    [names] = offered
    assert "load_tools" not in names and "notes__find" not in names


def test_a_chat_with_a_set_to_load_is_not_told_it_lacks_load_tools(
    tmp_path: Path,
) -> None:
    config = config_in(tmp_path)
    keyboard, screen, errors = typed(b"Hello.\n"), Screen(), io.StringIO()
    sent: list[ModelRequest] = []

    def choose(request: ModelRequest) -> ScriptedReply:
        # The first reply loads the set, so later requests list no load_tools.
        sent.append(request)
        if len(sent) == 1:
            load = ToolCallPart("c1", "load_tools", {"set": "notes"})
            return ScriptedReply((load,), "tool_calls")
        return answers(request)

    parts = parts_for(config, keyboard, screen, errors, choose)

    def tooling(each: Config, blobs: Any) -> Tooling:
        plain = parts.tooling(each, blobs)
        return dataclasses.replace(
            plain,
            tools=JoinedTools(plain.tools, notes_tools("Find made-up notes.")),
            connectors=Connectors(sets=(NOTES,)),
        )

    try:
        code = chat(config, None, dataclasses.replace(parts, tooling=tooling))
    finally:
        keyboard.close()
        keyboard.done()
    assert code == 0
    first, *later = sent
    assert "load_tools" in [tool.name for tool in first.tools]
    assert later and all(
        "load_tools" not in [tool.name for tool in each.tools] for each in later
    )
    line = not_in_this_session(("propose_job", "propose_skill"))
    for each in sent:
        told = [text for text in each.system if text.startswith("Not in this session")]
        assert told == [line]


def test_a_kill_of_the_chat_kills_the_local_servers_before_it_leaves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = config_in(tmp_path)
    keyboard, screen, errors = typed(b"Hello.\n"), Screen(), io.StringIO()

    def killed_while_asking(request: ModelRequest) -> ScriptedReply:
        # A plain kill comes while the model is asked.
        os.kill(os.getpid(), signal.SIGTERM)
        return answers(request)

    parts = parts_for(config, keyboard, screen, errors, killed_while_asking)
    killed: list[str] = []
    connectors = Connectors(kill=lambda: killed.append("servers"))

    def tooling(each: Config, blobs: Any) -> Tooling:
        return dataclasses.replace(parts.tooling(each, blobs), connectors=connectors)

    def left(code: int) -> None:
        raise SystemExit(code)

    monkeypatch.setattr(os, "_exit", left)
    try:
        with pytest.raises(SystemExit) as leaving:
            chat(config, None, dataclasses.replace(parts, tooling=tooling))
    finally:
        keyboard.close()
        keyboard.done()
    assert leaving.value.code == 128 + signal.SIGTERM
    assert killed == ["servers"]


def test_each_link_says_a_server_held_back_through_the_tools_notices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    told: list[Any] = []
    real = main_module.ServerLink

    def link(*args: Any) -> Any:
        told.append(args[4])
        return real(*args)

    monkeypatch.setattr(main_module, "ServerLink", link)
    tooling = built(with_folders(tmp_path, copy_text()))
    heard: list[str] = []
    tooling.connectors.held_back.send_to(heard.append)
    [on_held_back] = told
    on_held_back("notes", "notes is held back")
    assert heard == ["notes is held back."]
    asyncio.run(closed(tooling))


def test_the_undo_s_call_goes_through_the_links_the_tools_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reached: list[ServerLink] = []

    async def no_token(send: ServerSend, server: object) -> None:
        return None

    async def ready(link: ServerLink, token: object, timeout_s: float) -> Failure:
        reached.append(link)
        return Failure("unavailable", "none", "Made up: not opened.", "test")

    monkeypatch.setattr(ServerSend, "first_token", no_token)
    monkeypatch.setattr(ServerLink, "ready", ready)
    tooling = built(with_folders(tmp_path, copy_text()))
    compensator = tooling.connectors.compensator
    assert compensator is not None
    recipe: JsonObject = {
        "kind": "compensate",
        "v": 1,
        "server": "notes",
        "tool": "delete_note",
        "arguments": {"id": "n-7"},
    }

    async def both() -> None:
        await tooling.tools.call("notes__list_notes", {})
        await compensator.compensate(recipe)
        await tooling.connectors.close()

    asyncio.run(both())
    first, second = reached
    assert first is second


def test_the_undo_command_builds_a_compensator_only_for_reviewed_servers(
    tmp_path: Path,
) -> None:
    (tmp_path / "reviewed").mkdir()
    (tmp_path / "not").mkdir()
    reviewed = with_folders(tmp_path / "reviewed", copy_text())
    connectors = undo_parts(
        reviewed, FakeSecrets({}), Redaction((), lambda store, name: None)
    ).connectors()
    assert connectors.compensator is not None
    asyncio.run(closed_connectors(connectors))
    not_reviewed = with_folders(tmp_path / "not", None)
    left = undo_parts(
        not_reviewed, FakeSecrets({}), Redaction((), lambda store, name: None)
    ).connectors()
    assert left.compensator is None
    assert len(left.left_out) == 1


async def closed_connectors(connectors: Connectors) -> None:
    await connectors.close()


def test_a_token_the_undo_command_reads_is_scrubbed_by_its_stores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = with_folders(tmp_path, copy_text())
    mapping = read_mapping("notes", HTTP_FILE.encode(), limits(tmp_path))
    assert isinstance(mapping, MappingFile)
    value = encoded(
        "notes", oauth_item(bound=bound_values(mapping.sign_in, mapping.transport))
    )
    assert isinstance(value, Secret)
    secrets = FakeSecrets({item_name("notes"): value.reveal()})
    scrubs: list[Redaction] = []

    def stores(
        folder: Path, config: Config, clock: Clock, redaction: Redaction
    ) -> Failure:
        scrubs.append(redaction)
        return Failure("unavailable", "none", "Made up: not opened.", "test")

    monkeypatch.setattr(main_module, "sqlite_stores", stores)
    parts = undo_parts(config, secrets, Redaction((), lambda store, name: None))
    parts.open_stores(Path(config.store.dir))
    connectors = parts.connectors()
    assert connectors.broker is not None
    broker = connectors.broker

    async def read() -> None:
        await broker.token("notes")
        await connectors.close()

    asyncio.run(read())
    [redaction] = scrubs
    assert redaction.has_hit(b"made-up-refresh-0")
