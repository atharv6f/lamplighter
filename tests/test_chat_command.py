"""The chat command run in this process, on a real store, with a made-up model.

Input comes from a pipe and the screen is held in memory. A helper thread
plays the person: it waits for a line on the screen, then types or
presses Ctrl-C.
"""

import asyncio
import dataclasses
import io
import json
import os
import signal
import socket
import stat
import sys
import threading
import time
from collections.abc import Awaitable, Callable, Coroutine, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import httpx
import pytest

from lamplighter.adapters import (
    FakeSecrets,
    FakeWebSearch,
    ScriptedReply,
    ScriptedTool,
    ScriptedTools,
    SystemClock,
)
from lamplighter.adapters.builtin_tools import WebAccess, closed_web
from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryTraceCursor,
    InMemoryTraceSink,
)
from lamplighter.adapters.owner_rpc import error, line_of
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.adapters.redacting import Redaction
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteEffectLedger,
    SqliteEventLog,
    SqliteInbox,
    SqliteOutbox,
    open_database,
)
from lamplighter.app import main as main_module
from lamplighter.app.active_config import NO_CONFIG
from lamplighter.app.chat import (
    CODING_NEEDS_SERVICE,
    DELETED,
    EMPTIED,
    JOB_RUN_WAITS,
    LOCK_HELD,
    NO_WALL,
    NOT_A_ROOT,
    NOT_SENT,
    PROJECTOR_RAISED,
    SENDING_STOPPED,
    UNSETTLED,
    WAITING,
    ChatParts,
    Connectors,
    Stores,
    chat,
    listed,
    run_spec,
)
from lamplighter.app.child_tools import OpenChild, OpenedChild
from lamplighter.app.config import Config, load_config
from lamplighter.app.config_record import config_record
from lamplighter.app.main import builtin_tooling, chat_parts, main
from lamplighter.app.own_context import OwnContext
from lamplighter.app.own_files import ReadSkill
from lamplighter.app.owner import OWNER_FILE
from lamplighter.app.policy_settings import check_rules
from lamplighter.app.secrets import KEY_IN_SHELL
from lamplighter.app.shared_work_folder import SharedWorkFolder
from lamplighter.app.single_instance import lock_store
from lamplighter.app.tool_folders import THROUGH_A_LINK
from lamplighter.core import (
    CLAIMS_REF,
    FIXED_TEXTS,
    Rule,
    SkillEntry,
    SubRunSettings,
    config_id,
    front_texts,
)
from lamplighter.core.asking import with_asking_rule
from lamplighter.core.harness_texts import EXPLORE_SYSTEM, READER_SYSTEM
from lamplighter.ports import (
    JOBS_CHANNEL,
    SUB_RUN_CHANNEL,
    USER_MESSAGE,
    ActChange,
    CheckRef,
    ChildStart,
    Command,
    EffectLedger,
    Event,
    EventLog,
    ExecResult,
    Failure,
    Inbound,
    Inbox,
    JobResult,
    JsonObject,
    JsonValue,
    ModelContent,
    ModelRequest,
    NewEvent,
    Outbound,
    Outbox,
    Sender,
    Span,
    SubRunOrigin,
    TextPart,
    ThingName,
    ToolCallPart,
    ToolResult,
    ToolSpec,
    TraceCursor,
    TracePlace,
    TraceSink,
    Usage,
    WorkspaceAsk,
    config_record_id,
    out_id_for,
    to_plain,
)
from lamplighter.ports.owner_link import refusal
from tests.closed_at_end import close_at_end
from tests.config_kit import put_in_use
from tests.deleted_kit import session_delete
from tests.model_by_request import (
    Choose,
    ModelByRequest,
    assistant_turns,
    model_set,
)
from tests.model_samples import PROFILE
from tests.no_reader import no_reader, only_reader
from tests.open_handles import handles_on
from tests.projector_kit import DOWN
from tests.redaction_kit import MADE_UP_KEY, NO_SECRETS, keychain_with_key
from tests.run_history import AT, inbound
from tests.service_kit import place_of
from tests.settings_text import with_browser, with_profile
from tests.span_checks import spans_with_requests
from tests.span_count import promised_spans
from tests.store_samples import action
from tests.stub_tools import StubTools
from tests.terminal_kit import Keyboard, Screen, typed
from tests.test_service_run_config import every_event
from tests.tooling_kit import (
    ENDED_WELL,
    Answer,
    tooling_for,
    undoing_tooling_for,
    with_connectors,
    with_tool_folders,
)
from tests.trace_place_kit import PLACE
from tests.turn_parts_kit import make_active, same_models, same_tooling
from tests.workspace_kit import code_request

# A made-up revision: a commit with a mark for uncommitted changes.
REVISION = "5" * 40 + "+dirty.0123456789ab"

SETTINGS = Path(__file__).parents[1] / "lamplighter.toml"
CHAT_SECONDS = 20.0
USAGE = Usage(input_uncached=100, cache_read=0, cache_write=0, output=20)


def config_in(tmp_path: Path) -> Config:
    config = with_tool_folders(load_config(SETTINGS), tmp_path / "store")
    return dataclasses.replace(
        with_profile(config, PROFILE),
        run=dataclasses.replace(config.run, model_max_output=1_000),
    )


def answers(request: ModelRequest) -> ScriptedReply:
    turn = assistant_turns(request)
    return ScriptedReply((TextPart(text=f"Answer {turn + 1}."),), "end", USAGE)


def waits_a_minute(request: ModelRequest) -> ScriptedReply:
    if assistant_turns(request) == 0:
        wait = ToolCallPart(id="c1", name="wait", arguments={"seconds": 60})
        return ScriptedReply((wait,), "tool_calls", USAGE)
    return ScriptedReply((TextPart(text="Waited."),), "end", USAGE)


def parts_for(
    config: Config,
    keyboard: Keyboard,
    screen: io.StringIO,
    errors: io.StringIO,
    choose: Choose = answers,
    answer: Answer = lambda command: ENDED_WELL,
    sink: TraceSink | None = None,
    cursor: TraceCursor | None = None,
) -> ChatParts:
    make_active(config)
    return chat_parts(
        config,
        place_of(config),
        same_models(model_set(config, ModelByRequest(choose))),
        same_tooling(undoing_tooling_for(config, StubTools(SystemClock()), answer)),
        sink or InMemoryTraceSink(),
        cursor or InMemoryTraceCursor(),
        keyboard.reader,
        screen,
        errors,
        REVISION,
        no_reader,
        NO_SECRETS,
    )


def chat_with(
    tmp_path: Path,
    keyboard: Keyboard,
    session: str | None = None,
    choose: Choose = answers,
    person: Callable[[Screen], None] | None = None,
    answer: Answer = lambda command: ENDED_WELL,
    config: Config | None = None,
    sink: TraceSink | None = None,
    cursor: TraceCursor | None = None,
    opened: list[Stores] | None = None,
    reader: OpenChild | None = None,
    connectors: Connectors | None = None,
    changed: Callable[[ChatParts], ChatParts] = lambda parts: parts,
) -> tuple[int, str, str]:
    """Run one chat, with the person playing beside it, and give what it did.

    `connectors`, when given, are the chat's connectors in place of none.
    `changed` gives the parts the chat runs on, from those the kit made.
    """
    screen, errors = Screen(), io.StringIO()
    playing = threading.Thread(target=person, args=(screen,)) if person else None
    if playing:
        playing.start()
    # A chat that never ends would hang the test run. Ending its input after
    # a bound makes it a failed test instead.
    timed_out = threading.Event()

    def end_input() -> None:
        timed_out.set()
        keyboard.close()

    watchdog = threading.Timer(CHAT_SECONDS, end_input)
    watchdog.start()
    try:
        config = config or config_in(tmp_path)
        parts = parts_for(
            config, keyboard, screen, errors, choose, answer, sink, cursor
        )
        if opened is not None:
            parts = dataclasses.replace(parts, open_stores=_noted(parts, opened))
        parts = dataclasses.replace(parts, reader=only_reader(reader))
        if connectors is not None:
            tooling = with_connectors(parts.tooling, connectors)
            parts = dataclasses.replace(parts, tooling=tooling)
        code = chat(config, session, changed(parts))
    finally:
        watchdog.cancel()
        keyboard.close()
        if playing:
            playing.join(CHAT_SECONDS)
        keyboard.done()
    assert not timed_out.is_set(), "the chat did not end by itself"
    return code, screen.getvalue(), errors.getvalue()


def _noted(
    parts: ChatParts, opened: list[Stores]
) -> Callable[[Path], Stores | Failure]:
    """Open the stores as the chat does, and note them for the test."""

    def open_stores(folder: Path) -> Stores | Failure:
        stores = parts.open_stores(folder)
        if not isinstance(stores, Failure):
            opened.append(stores)
        return stores

    return open_stores


def test_a_first_chat_keeps_its_store_private_and_answers_each_line(
    tmp_path: Path,
) -> None:
    keyboard = Keyboard()

    def person(screen: Screen) -> None:
        # Each line is typed once the prompt or the answer before it is
        # shown. A line typed during a run joins that run, and gets no
        # answer of its own.
        if screen.wait_for("> "):
            keyboard.type(b"Hello.\n")
        if screen.wait_for("Answer 1.\n> "):
            keyboard.type(b"Again.\n")
            screen.wait_for("Answer 2.\n> ")
        keyboard.close()

    code, screen, errors = chat_with(tmp_path, keyboard, person=person)
    assert (code, errors) == (0, "")
    folder = tmp_path / "store"
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert (folder / "state.db").is_file()
    session = screen.splitlines()[0].removeprefix("Session ")
    assert screen == (
        f"Session {session}\n"
        f"> [model call 1]\nAnswer 1.\n> "
        f"[model call 1]\nAnswer 2.\n> "
    )


def test_a_new_session_is_started_and_its_id_printed(tmp_path: Path) -> None:
    code, screen, _ = chat_with(tmp_path, typed(b"Hello.\n"))
    assert code == 0
    session = screen.splitlines()[0].removeprefix("Session ")
    connection = open_database(tmp_path / "store" / "state.db", 5.0)
    assert not isinstance(connection, Failure)
    events = asyncio.run(SqliteEventLog(connection, {}, 10_000).read(session, 0))
    connection.close()
    assert not isinstance(events, Failure)
    assert [e.type for e in events if e.type in ("run_started", "run_end")] == [
        "run_started",
        "run_end",
    ]


def test_a_run_saves_the_portable_id_and_the_code_revision_it_was_given(
    tmp_path: Path,
) -> None:
    code, screen, _ = chat_with(tmp_path, typed(b"Hello.\n"))
    assert code == 0
    session = screen.splitlines()[0].removeprefix("Session ")
    connection = open_database(tmp_path / "store" / "state.db", 5.0)
    assert not isinstance(connection, Failure)
    events = asyncio.run(SqliteEventLog(connection, {}, 10_000).read(session, 0))
    connection.close()
    assert not isinstance(events, Failure)
    config = config_in(tmp_path)
    tooling = tooling_for(config, StubTools(SystemClock()))(InMemoryBlobStore(10))
    portable = run_spec(config, tooling, REVISION, kept_here=False).portable_config_id
    (started,) = [e.payload for e in events if e.type == "run_started"]
    assert started["code_revision"] == REVISION
    assert started["portable_config_id"] == portable


def test_the_run_spec_gives_one_portable_id_for_one_settings_file_on_two_folders(
    tmp_path: Path,
) -> None:
    config = config_in(tmp_path)
    tooling = tooling_for(config, StubTools(SystemClock()))(InMemoryBlobStore(10))
    moved = dataclasses.replace(
        config,
        tools=dataclasses.replace(
            config.tools, work_dir="/made-up/moved", scratch_dir="/made-up/other"
        ),
    )
    here = run_spec(config, tooling, REVISION, kept_here=False)
    there = run_spec(moved, tooling, "x", kept_here=False)
    assert here.portable_config_id == there.portable_config_id
    assert here.config_id != there.config_id
    assert (here.code_revision, there.code_revision) == (REVISION, "x")


def test_the_run_spec_of_a_stored_config_gives_the_id_it_is_stored_under(
    tmp_path: Path,
) -> None:
    # A record can lose a part when it is built to run here, such as a
    # description of a tool the code no longer has; its runs still name it.
    config = dataclasses.replace(config_in(tmp_path), stored_as="ab" * 32)
    tooling = tooling_for(config, StubTools(SystemClock()))(InMemoryBlobStore(10))
    spec = run_spec(config, tooling, REVISION, kept_here=False)
    assert spec.portable_config_id == "ab" * 32


def test_a_session_given_by_id_is_carried_on_with_no_session_line(
    tmp_path: Path,
) -> None:
    chat_with(tmp_path, typed(b"Hello.\n"), session="kitchen")
    code, screen, _ = chat_with(tmp_path, typed(b"Again.\n"), session="kitchen")
    assert code == 0
    assert "Session " not in screen
    # The model saw the first exchange, so this is its second answer.
    assert "Answer 2." in screen


def test_a_session_id_that_breaks_the_id_rule_is_refused(tmp_path: Path) -> None:
    code, screen, errors = chat_with(tmp_path, typed(b""), session="-rm")
    assert (code, screen) == (1, "")
    assert "breaks the id rule" in errors
    # Only the ledger that made the config active is in the store.
    assert [path.name for path in (tmp_path / "store").iterdir()] == ["loop"]


def test_a_second_process_on_the_store_is_refused(tmp_path: Path) -> None:
    held = lock_store(tmp_path / "store")
    assert held is not None
    try:
        code, screen, errors = chat_with(tmp_path, typed(b"Hello.\n"))
    finally:
        os.close(held)
    assert (code, screen, errors) == (1, "", LOCK_HELD + "\n")
    assert not (tmp_path / "store" / "state.db").exists()
    assert LOCK_HELD == "Another lamplighter process is using this store."


def test_the_lock_makes_a_missing_store_folder_open_to_you_alone(
    tmp_path: Path,
) -> None:
    # The chat's first start may find no store folder, and it holds your
    # messages.
    folder = tmp_path / "store"
    held = lock_store(folder)
    assert held is not None
    os.close(held)
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700


def test_the_lock_is_free_again_once_the_chat_has_ended(tmp_path: Path) -> None:
    chat_with(tmp_path, typed(b""))
    held = lock_store(tmp_path / "store")
    assert held is not None
    os.close(held)


@dataclass
class Saved:
    """The stores of a chat's store folder, to fill before the chat starts."""

    log: EventLog
    inbox: Inbox
    outbox: Outbox
    ledger: EffectLedger


def fill(tmp_path: Path, step: Callable[[Saved], Coroutine[Any, Any, None]]) -> None:
    folder = tmp_path / "store"
    folder.mkdir(mode=0o700)
    connection = open_database(folder / "state.db", 5.0)
    assert not isinstance(connection, Failure)
    clock = SystemClock()
    saved = Saved(
        SqliteEventLog(connection, {}, 10_000),
        SqliteInbox(connection, 10_000),
        SqliteOutbox(connection, clock, 10_000),
        SqliteEffectLedger(connection, clock, 10_000),
    )
    asyncio.run(step(saved))
    connection.close()


async def an_open_run(saved: Saved, session: str) -> None:
    started = NewEvent(type="run_started", v=1, payload={}, at=AT, run_id="r-1")
    assert await saved.log.append(session, [started], 0) == 1


async def unsettled_in_an_open_run(saved: Saved) -> None:
    await an_open_run(saved, "sess-b")
    begun = await saved.ledger.begin(action("sess-b"), None, None)
    assert not isinstance(begun, Failure)


async def unsettled_with_no_open_run(saved: Saved) -> None:
    begun = await saved.ledger.begin(action("sess-b"), None, None)
    assert not isinstance(begun, Failure)


@pytest.mark.parametrize(
    "unsettled", [unsettled_in_an_open_run, unsettled_with_no_open_run]
)
def test_an_action_whose_outcome_is_not_known_is_counted_and_the_chat_starts(
    tmp_path: Path, unsettled: Callable[[Saved], Coroutine[Any, Any, None]]
) -> None:
    fill(tmp_path, unsettled)
    code, screen, errors = chat_with(tmp_path, typed(b"Hello.\n"), session="sess-a")
    assert (code, errors) == (0, "")
    assert UNSETTLED.format(n=1) in screen.splitlines()
    assert "Answer 1." in screen
    assert UNSETTLED.format(n=1) == (
        "Actions whose outcome is not known: 1."
        " List them with: lamplighter store sessions"
    )


def test_the_first_command_runs_before_the_first_message_and_brings_on_the_wall(
    tmp_path: Path,
) -> None:
    seen: list[Command] = []

    def answer(command: Command) -> ExecResult | Failure:
        seen.append(command)
        return ENDED_WELL

    code, screen, _ = chat_with(tmp_path, typed(b"Hello.\n"), answer=answer)
    assert code == 0 and "Answer 1." in screen
    config = config_in(tmp_path)
    assert seen == [
        Command(
            argv=("/usr/bin/true",),
            cwd=config.tools.work_dir,
            env={},
            profile="read_only",
            wall_ms=5_000,
            capture_bytes=1_000,
        )
    ]
    assert not any("sandbox" in line for line in screen.splitlines())


def test_a_wall_that_is_down_is_said_and_the_chat_starts(tmp_path: Path) -> None:
    down = Failure("unavailable", "none", "The wall needs macOS.", "test")
    code, screen, errors = chat_with(
        tmp_path, typed(b"Hello.\n"), answer=lambda command: down
    )
    assert (code, errors) == (0, "")
    line = NO_WALL.format(message=down.message)
    assert line in screen.splitlines()
    assert line == (
        "The sandbox is not available: The wall needs macOS. Commands and"
        " searches will fail. File tools and web tools still work."
    )
    assert screen.index(line) < screen.index("Answer 1.")


def test_another_failure_of_the_first_command_is_not_called_a_wall_down(
    tmp_path: Path,
) -> None:
    refused = Failure("invalid_input", "none", "made-up", "test")
    code, screen, _ = chat_with(
        tmp_path, typed(b"Hello.\n"), answer=lambda command: refused
    )
    assert code == 0 and "sandbox" not in screen


def test_the_start_makes_the_tool_folders_private(tmp_path: Path) -> None:
    code, _, _ = chat_with(tmp_path, typed(b""))
    tools = config_in(tmp_path).tools
    assert code == 0
    for folder in (
        tools.work_dir,
        tools.scratch_dir,
        f"{tools.scratch_dir}/home",
        f"{tools.scratch_dir}/tmp",
    ):
        assert stat.S_IMODE(os.stat(folder).st_mode) == 0o700, folder


def test_a_work_folder_reached_through_a_link_stops_the_start(tmp_path: Path) -> None:
    config = config_in(tmp_path)
    real = tmp_path / "real-work"
    real.mkdir()
    Path(config.tools.work_dir).symlink_to(real)
    code, screen, errors = chat_with(tmp_path, typed(b"Hello.\n"), config=config)
    assert (code, screen) == (1, "")
    assert errors == (
        THROUGH_A_LINK.format(
            setting="tools.work_dir", path=config.tools.work_dir, real=real
        )
        + "\n"
    )
    assert errors == (
        f"tools.work_dir is {config.tools.work_dir}, which is reached through a"
        f" symbolic link to {real}. Write the resolved path in the settings file.\n"
    )


def test_a_rule_for_a_tool_that_is_not_listed_stops_the_start(tmp_path: Path) -> None:
    config = config_in(tmp_path)
    typo = Rule(id="no_fetch", decision="deny", tool="web_fech")
    rules = (*config.policy.rules, typo)
    config = dataclasses.replace(
        config, policy=dataclasses.replace(config.policy, rules=rules)
    )
    code, screen, errors = chat_with(tmp_path, typed(b"Hello.\n"), config=config)
    assert (code, screen) == (1, "")
    assert errors == "policy.rules[5] (no_fetch): web_fech is not a listed tool\n"


def test_a_rule_for_the_explorer_is_checked_against_the_listed_tools(
    tmp_path: Path,
) -> None:
    config = config_in(tmp_path)
    tooling = tooling_for(config, StubTools(SystemClock()))(InMemoryBlobStore(10))
    explore = Rule(id="no_explore", decision="deny", tool="explore")
    assert "explore" in listed(tooling.tools, config)
    check_rules((*config.policy.rules, explore), listed(tooling.tools, config))
    none = dataclasses.replace(config, sub_runs=SubRunSettings(offered=False))
    assert "explore" not in listed(tooling.tools, none)


def test_a_rule_can_keep_a_run_from_making_artifacts(tmp_path: Path) -> None:
    # They never ask, so a rule is how you would stop them. The same settings
    # hold for a chat that has none of the tools.
    config = config_in(tmp_path)
    tooling = tooling_for(config, StubTools(SystemClock()))(InMemoryBlobStore(10))
    none = Rule(id="none_made", decision="deny", tool="make_artifact")
    check_rules((*config.policy.rules, none), listed(tooling.tools, config))


async def waiting_work(saved: Saved) -> None:
    await an_open_run(saved, "sess-d")
    await saved.inbox.accept(inbound("b1", session="sess-b"))
    left = Outbound(
        out_id=out_id_for("sess-c", 4), session_id="sess-c", kind="reply", text="Hi."
    )
    assert await saved.outbox.enqueue(left) is None
    # Work for the session being opened is carried on, not listed.
    await saved.inbox.accept(inbound("a1", session="sess-a"))


def test_other_sessions_with_work_waiting_are_listed(tmp_path: Path) -> None:
    fill(tmp_path, waiting_work)
    code, screen, _ = chat_with(tmp_path, typed(b""), session="sess-a")
    assert code == 0
    listed = [line for line in screen.splitlines() if "unfinished work" in line]
    assert listed == [
        WAITING.format(id=other) for other in ("sess-b", "sess-c", "sess-d")
    ]
    assert listed[0] == (
        "Session sess-b has unfinished work."
        " Carry it on with: lamplighter chat --session sess-b"
    )
    assert "Answer 1." in screen


CHILD = "c" + "1" * 24


async def a_childs_open_run(saved: Saved) -> None:
    # A sub-run's child of sess-b, with a run open and a notice left.
    parent: JsonValue = {
        "session_id": "sess-b",
        "run_id": "r-1",
        "intent_seq": 3,
        "kind": "read_pages",
        "depth": 1,
    }
    payload: JsonObject = {"channel": SUB_RUN_CHANNEL, "parent": parent}
    batch = [
        NewEvent(type="session_started", v=1, payload=payload, at=AT),
        NewEvent(type="run_started", v=1, payload={}, at=AT, run_id="r-2"),
    ]
    assert await saved.log.append(CHILD, batch, 0) == 2
    left = Outbound(
        out_id=out_id_for(CHILD, 4), session_id=CHILD, kind="notice", text="Hi."
    )
    assert await saved.outbox.enqueue(left) is None


def test_a_childs_work_is_listed_under_the_session_that_carries_it_on(
    tmp_path: Path,
) -> None:
    fill(tmp_path, a_childs_open_run)
    code, screen, _ = chat_with(tmp_path, typed(b""), session="sess-a")
    assert code == 0
    listed = [line for line in screen.splitlines() if "unfinished work" in line]
    assert listed == [WAITING.format(id="sess-b")]


async def a_stop_for_a_child_not_started(saved: Saved) -> None:
    # A kill left the parent's stop before the child's session began, so
    # only the row's origin names sess-e.
    origin = SubRunOrigin("sess-e", "r-1", 3, "read_pages", 1)
    stop = dataclasses.replace(
        inbound("p1", session=CHILD),
        channel=SUB_RUN_CHANNEL,
        kind="command",
        command="stop",
        sub_run=origin,
    )
    assert not isinstance(await saved.inbox.accept(stop), Failure)


def test_a_row_for_a_child_not_started_is_listed_under_its_parent(
    tmp_path: Path,
) -> None:
    fill(tmp_path, a_stop_for_a_child_not_started)
    code, screen, _ = chat_with(tmp_path, typed(b""), session="sess-a")
    assert code == 0
    listed = [line for line in screen.splitlines() if "unfinished work" in line]
    assert listed == [WAITING.format(id="sess-e")]


def test_a_chat_will_not_carry_on_a_sub_runs_child(tmp_path: Path) -> None:
    fill(tmp_path, a_childs_open_run)
    code, screen, errors = chat_with(tmp_path, typed(b"Hello.\n"), session=CHILD)
    assert (code, screen) == (1, "")
    assert errors == NOT_A_ROOT.format(id=CHILD, root="sess-b") + "\n"


def test_a_chat_will_not_carry_on_a_deleted_session(tmp_path: Path) -> None:
    chat_with(tmp_path, typed(b"Hello.\n"), session="kitchen")
    connection = open_database(tmp_path / "store" / "state.db", 5.0)
    assert not isinstance(connection, Failure)
    acts = SqliteActStore(connection, SystemClock(), 100_000)
    change = ActChange(delete=session_delete("kitchen"))
    assert not isinstance(asyncio.run(acts.save(None, change)), Failure)
    code, screen, errors = chat_with(tmp_path, typed(b"Again.\n"), session="kitchen")
    assert (code, screen, errors) == (1, "", DELETED.format(id="kitchen") + "\n")
    name = ThingName("chat", "kitchen")
    assert not isinstance(
        asyncio.run(acts.save(None, ActChange(empty=(name,)))), Failure
    )
    _, _, errors = chat_with(tmp_path, typed(b"Again.\n"), session="kitchen")
    assert errors == EMPTIED.format(id="kitchen") + "\n"
    # The line isn't saved, so nothing waits for a session that takes none.
    lines = connection.execute("SELECT count(*) FROM inbox").fetchone()
    assert lines == (0,)
    connection.close()


CODER = "sess-code"
CODING_ASK = WorkspaceAsk("w" + "1" * 16, code_request())


async def a_coding_run(saved: Saved) -> None:
    # A coding session whose first run asked for a copy, and ended.
    asked: JsonObject = {"kept_here": False, "asked": to_plain(CODING_ASK)}
    started = NewEvent(type="run_started", v=1, payload=asked, at=AT, run_id="r-1")
    assert await saved.log.append(CODER, [started], 0) == 1


async def a_coding_first_line(saved: Saved) -> None:
    # A coding session whose first line, asking for a copy, waits for its run.
    line = dataclasses.replace(
        inbound("line-1", "Add a discount.", CODER), workspace=CODING_ASK
    )
    assert not isinstance(await saved.inbox.accept(line), Failure)


@pytest.mark.parametrize("step", [a_coding_run, a_coding_first_line])
def test_a_chat_will_not_carry_on_a_coding_session(
    tmp_path: Path, step: Callable[[Saved], Coroutine[Any, Any, None]]
) -> None:
    # It has no coding lane, so it would work outside the session's copy.
    fill(tmp_path, step)
    code, screen, errors = chat_with(tmp_path, typed(b"Hello.\n"), session=CODER)
    assert (code, screen) == (1, "")
    assert errors == CODING_NEEDS_SERVICE.format(id=CODER) + "\n"


def test_a_missing_key_is_said_and_nothing_is_made(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = tmp_path / "lamplighter.toml"
    settings.write_text(
        SETTINGS.read_text().replace(
            'dir = "~/.lamplighter"', f'dir = "{tmp_path / "store"}"'
        )
    )
    put_in_use(settings)
    assert main(["--config", str(settings), "chat"], FakeSecrets({})) == 1
    assert capsys.readouterr().err == (
        "There is no secret named anthropic.\n"
        "security add-generic-password -U -s lamplighter -a anthropic -w\n"
    )
    # Only the config made active before the chat is in the store.
    assert [path.name for path in (tmp_path / "store").iterdir()] == ["loop"]


def test_a_chat_with_no_config_in_use_says_so_and_makes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = tmp_path / "lamplighter.toml"
    settings.write_text(
        SETTINGS.read_text().replace(
            'dir = "~/.lamplighter"', f'dir = "{tmp_path / "store"}"'
        )
    )
    assert main(["--config", str(settings), "chat"], keychain_with_key()) == 1
    assert capsys.readouterr().err == NO_CONFIG + "\n"
    assert not (tmp_path / "store").exists()


def test_a_chat_runs_the_config_in_use_when_the_draft_does_not_load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[Config] = []

    def no_chat(config: Config, *args: object) -> int:
        ran.append(config)
        return 0

    monkeypatch.setattr(main_module, "chat", no_chat)
    nothing = (tmp_path / "typed").open("w+")
    monkeypatch.setattr(sys, "stdin", nothing)
    settings = tmp_path / "lamplighter.toml"
    text = SETTINGS.read_text().replace(
        'dir = "~/.lamplighter"', f'dir = "{tmp_path / "store"}"'
    )
    settings.write_text(text)
    in_use = put_in_use(settings)
    settings.write_text(text.replace("[run]\n", "[run]\nmade_up = 1\n"))
    try:
        assert main(["--config", str(settings), "chat"], keychain_with_key()) == 0
    finally:
        nothing.close()
    [config] = ran
    assert config_record_id(config_record(config)) == in_use
    assert config.stored_as == in_use


def test_the_key_read_at_start_is_the_one_the_stores_scrub(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    given: list[Redaction] = []
    real = main_module.chat_parts

    def parts(*args: Any) -> ChatParts:
        given.append(args[-1])
        return real(*args)

    def no_chat(*args: object) -> int:
        return 0

    monkeypatch.setattr(main_module, "chat_parts", parts)
    monkeypatch.setattr(main_module, "chat", no_chat)
    # pytest's own standard input has no file number to read from.
    nothing = (tmp_path / "typed").open("w+")
    monkeypatch.setattr(sys, "stdin", nothing)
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
    [redaction] = given
    assert redaction.has_hit(f"the key is {MADE_UP_KEY}".encode())


def test_a_key_in_the_shell_is_taken_out_and_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "made-up-shell-key")
    settings = tmp_path / "lamplighter.toml"
    settings.write_text(
        SETTINGS.read_text().replace(
            'dir = "~/.lamplighter"', f'dir = "{tmp_path / "store"}"'
        )
    )
    put_in_use(settings)
    assert main(["--config", str(settings), "chat"], FakeSecrets({})) == 1
    assert "ANTHROPIC_API_KEY" not in os.environ
    # The key is read first, so its refusal is all that is said.
    assert "made-up-shell-key" not in capsys.readouterr().err
    monkeypatch.setenv("ANTHROPIC_API_KEY", "made-up-shell-key")
    assert (
        main(["--config", str(settings), "secrets", "check"], keychain_with_key()) == 0
    )
    said = capsys.readouterr()
    assert said.out.startswith("anthropic: found, read in ")
    assert KEY_IN_SHELL + "\n" in said.err
    assert "ANTHROPIC_API_KEY" not in os.environ


def press_ctrl_c() -> None:
    os.kill(os.getpid(), signal.SIGINT)


def test_ctrl_c_at_the_prompt_leaves_with_code_0(tmp_path: Path) -> None:
    def person(screen: Screen) -> None:
        if screen.wait_for("> "):
            press_ctrl_c()

    # The input stays open, as in a terminal, so only Ctrl-C ends the chat.
    code, screen, errors = chat_with(tmp_path, Keyboard(), person=person)
    assert (code, errors) == (0, "")
    assert screen.endswith("> ")


def test_ctrl_c_during_a_tool_call_stops_the_run_and_the_prompt_comes_back(
    tmp_path: Path,
) -> None:
    keyboard = Keyboard()
    seen: list[bool] = []

    def person(screen: Screen) -> None:
        keyboard.type(b"Wait a minute.\n")
        if screen.wait_for("[tool wait]"):
            press_ctrl_c()
            stopped = "[Stopped.]"
            seen.append(screen.wait_for(f"{stopped}\n> "))
        keyboard.close()

    code, screen, _ = chat_with(
        tmp_path, keyboard, choose=waits_a_minute, person=person
    )
    assert code == 0
    assert seen == [True]
    assert "Waited." not in screen


def test_the_end_of_input_during_a_run_still_shows_the_reply(tmp_path: Path) -> None:
    code, screen, _ = chat_with(tmp_path, typed(b"Hello."))
    assert code == 0
    assert "Answer 1." in screen


def test_the_run_spec_carries_the_wall_and_its_id_covers_every_part(
    tmp_path: Path,
) -> None:
    config = config_in(tmp_path)
    tooling = tooling_for(config, StubTools(SystemClock()))(InMemoryBlobStore(10))
    spec = run_spec(config, tooling, REVISION, kept_here=False)
    assert spec.wall == {"adapter": "fake"}
    assert config.browser is not None
    # The repo's settings label each model and say where the local one's
    # weights come from. Neither changes what a run does, so neither is in
    # the id.
    assert all(entry.label is not None for entry in config.models)
    assert any(e.local is not None and e.local.weights for e in config.models)
    as_run_uses = tuple(
        dataclasses.replace(
            entry,
            label=None,
            local=None
            if entry.local is None
            else dataclasses.replace(entry.local, weights=None),
        )
        for entry in config.models
    )
    renamed = tuple(
        dataclasses.replace(entry, shown_as="Mine") for entry in config.models
    )
    named = dataclasses.replace(config, models=renamed)
    assert (
        run_spec(named, tooling, REVISION, kept_here=False).config_id == spec.config_id
    )
    assert spec.config_id == config_id(
        as_run_uses,
        config.routes,
        config.run,
        tooling.tools.list_tools(),
        dataclasses.asdict(config.tools),
        {"adapter": "fake"},
        False,
        config.context,
        config.own.files,
        config.policy,
        config.memory,
        config.sub_runs,
        ("explore", "research_web", "read_pages"),
        cast(JsonObject, to_plain(config.browser)),
        (),
        (),
        CLAIMS_REF,
        0,
        FIXED_TEXTS,
    )
    assert spec.memory == config.memory
    assert spec.max_record_bytes == config.store.max_record_bytes
    moved = dataclasses.replace(
        config, tools=dataclasses.replace(config.tools, work_dir="/made-up/moved")
    )
    assert (
        run_spec(moved, tooling, REVISION, kept_here=False).config_id != spec.config_id
    )
    kept_here = run_spec(config, tooling, REVISION, kept_here=True)
    assert kept_here.config_id != spec.config_id
    assert kept_here.portable_config_id == spec.portable_config_id
    off = dataclasses.replace(
        config, memory=dataclasses.replace(config.memory, enabled=False)
    )
    without_memory = run_spec(off, tooling, REVISION, kept_here=False)
    assert without_memory.memory is None
    assert without_memory.config_id != spec.config_id
    assert without_memory.portable_config_id != spec.portable_config_id
    no_browser = dataclasses.replace(config, browser=None)
    without_browser = run_spec(no_browser, tooling, REVISION, kept_here=False)
    assert without_browser.config_id != spec.config_id


def test_a_run_is_offered_each_kind_of_helper_unless_no_sub_run_may_start(
    tmp_path: Path,
) -> None:
    config = config_in(tmp_path)
    tooling = tooling_for(config, StubTools(SystemClock()))(InMemoryBlobStore(10))
    spec = run_spec(config, tooling, REVISION, kept_here=False)
    assert spec.sub_runs == ("explore", "research_web", "read_pages")
    assert spec.sub_run_output_cap == config.tools.output_cap_chars
    none = dataclasses.replace(config, sub_runs=SubRunSettings(offered=False))
    without = run_spec(none, tooling, REVISION, kept_here=False)
    assert without.sub_runs == ()
    assert without.config_id != spec.config_id
    assert without.portable_config_id != spec.portable_config_id


def test_the_run_spec_holds_the_models_and_the_routes_of_the_settings(
    tmp_path: Path,
) -> None:
    config = config_in(tmp_path)
    tooling = tooling_for(config, StubTools(SystemClock()))(InMemoryBlobStore(10))
    spec = run_spec(config, tooling, REVISION, kept_here=False)
    assert spec.models == tuple(entry.named() for entry in config.models)
    assert spec.routes == config.routes
    assert not spec.kept_here
    [scripted] = [model for model in spec.models if model.profile.adapter == "scripted"]
    assert (scripted.name, scripted.profile.model) == ("frontier", "made-up-1")


def test_main_builds_the_built_in_tools_behind_the_wall(tmp_path: Path) -> None:
    config = config_in(tmp_path)
    Path(config.tools.work_dir).mkdir()
    built = builtin_tooling(
        config, SystemClock(), closed_web(), SharedWorkFolder(config.tools.work_dir)
    )(InMemoryBlobStore(10))
    close_at_end(built.close)
    assert [entry.spec.name for entry in built.tools.list_tools()] == [
        "edit_file",
        "load_skill",
        "look_at_page",
        "read_file",
        "read_only_shell",
        "read_output",
        "search_files",
        "shell",
        "web_fetch",
        "web_search",
        "write_file",
        "zoom_image",
    ]
    assert built.executor.wall()["adapter"] == "seatbelt"


def test_the_built_in_tools_reach_the_web_only_through_the_access_given(
    tmp_path: Path,
) -> None:
    config = config_in(tmp_path)
    Path(config.tools.work_dir).mkdir()
    asked: list[str] = []

    async def resolve(host: str, port: int) -> tuple[str, ...]:
        del port
        asked.append(host)
        raise socket.gaierror(socket.EAI_NONAME, "Made-up: no such name.")

    def transport() -> httpx.AsyncBaseTransport:
        raise AssertionError("no fetch gets past the lookup")

    web = WebAccess(resolve=resolve, transport=transport, search=FakeWebSearch())
    built = builtin_tooling(
        config, SystemClock(), web, SharedWorkFolder(config.tools.work_dir)
    )(InMemoryBlobStore(10))
    close_at_end(built.close)
    fetched = asyncio.run(
        built.tools.call("web_fetch", {"url": "https://made-up.example/"})
    )
    assert isinstance(fetched, ToolResult), fetched
    assert fetched.is_error
    assert asked == ["made-up.example"]


def test_the_chat_starts_on_the_real_tools_before_their_folders_exist(
    tmp_path: Path,
) -> None:
    # The built-in tools open the work folder when they are made, so the
    # folders must be made first. Off macOS the wall is down, and says so.
    config = config_in(tmp_path)
    screen, errors, keyboard = Screen(), io.StringIO(), typed(b"Hello.\n")
    make_active(config)
    # Closed as the chat ends.
    work = SharedWorkFolder(config.tools.work_dir)
    parts = chat_parts(
        config,
        place_of(config),
        same_models(model_set(config, ModelByRequest(answers))),
        same_tooling(builtin_tooling(config, SystemClock(), closed_web(), work)),
        InMemoryTraceSink(),
        InMemoryTraceCursor(),
        keyboard.reader,
        screen,
        errors,
        REVISION,
        no_reader,
        NO_SECRETS,
    )
    try:
        code = chat(config, None, parts)
    finally:
        keyboard.close()
        keyboard.done()
    assert (code, errors.getvalue()) == (0, "")
    assert "Answer 1." in screen.getvalue()
    if sys.platform != "darwin":
        assert "The sandbox is not available: The wall needs macOS" in (
            screen.getvalue()
        )
    # The chat closed what its tools held open on the work folder.
    assert handles_on(Path(config.tools.work_dir)) == 0


def test_a_tool_whose_schema_the_check_cannot_read_stops_the_start(
    tmp_path: Path,
) -> None:
    async def run(arguments: JsonObject) -> ToolResult:
        del arguments
        return ToolResult("Listed.", False, "none")

    schema: JsonObject = {
        "type": "object",
        "properties": {"names": {"type": "string", "pattern": "^made-up"}},
    }
    tools = ScriptedTools([ScriptedTool(ToolSpec("listed", "Made up.", schema), run)])
    config = config_in(tmp_path)
    keyboard = typed(b"Hello.\n")
    screen = Screen()
    try:
        make_active(config)
        parts = chat_parts(
            config,
            place_of(config),
            same_models(model_set(config, ModelByRequest(answers))),
            same_tooling(tooling_for(config, tools)),
            InMemoryTraceSink(),
            InMemoryTraceCursor(),
            keyboard.reader,
            screen,
            io.StringIO(),
            REVISION,
            no_reader,
            NO_SECRETS,
        )
        with pytest.raises(ValueError, match="the schema of listed: names.pattern$"):
            chat(config, None, parts)
    finally:
        keyboard.done()
    assert "Hello" not in screen.getvalue()


def log_of(tmp_path: Path) -> list[Event]:
    """Give every event of the store the chat left behind."""
    connection = open_database(tmp_path / "store" / "state.db", 5.0)
    assert not isinstance(connection, Failure)
    try:
        events = asyncio.run(SqliteEventLog(connection, {}, 10_000).tail(0, 10_000))
    finally:
        connection.close()
    assert not isinstance(events, Failure)
    return list(events)


def cursor_at(cursor: TraceCursor) -> int:
    mark = asyncio.run(cursor.read())
    assert not isinstance(mark, Failure)
    return mark.pos


class AnsweringSink:
    """A sink whose every export is answered by the test, and counted."""

    def __init__(
        self, answer: Callable[[Sequence[Span]], Awaitable[Failure | None]]
    ) -> None:
        self.answer = answer
        self.exports = 0

    @property
    def leaves_this_mac(self) -> bool:
        return False

    async def export(self, spans: Sequence[Span], place: TracePlace) -> Failure | None:
        self.exports += 1
        return await self.answer(spans)

    async def clear_other_places(
        self, trace_ids: Sequence[str], place: TracePlace
    ) -> Failure | None:
        return None

    async def forget(self, chat_id: str) -> Failure | None:
        raise AssertionError("a chat never deletes a session")


def two_lines(
    screen: Screen,
    keyboard: Keyboard,
    before_second: str,
    before_the_end: Callable[[], bool] = lambda: True,
) -> None:
    """Type a line, wait for `before_second` too, type another, end the input.

    The input ends once `before_the_end` holds, or after ten seconds.
    """
    keyboard.type(b"Hello.\n")
    if screen.wait_for("Answer 1.") and screen.wait_for(before_second):
        keyboard.type(b"Again.\n")
        screen.wait_for("Answer 2.")
    deadline = time.monotonic() + 10
    while not before_the_end() and time.monotonic() < deadline:
        time.sleep(0.02)
    keyboard.close()


def test_a_chat_sends_the_spans_of_its_runs_and_its_cursor_ends_at_the_log_end(
    tmp_path: Path,
) -> None:
    keyboard = Keyboard()
    sink, cursor = InMemoryTraceSink(), InMemoryTraceCursor()
    code, _, errors = chat_with(
        tmp_path,
        keyboard,
        person=lambda shown: two_lines(shown, keyboard, "Answer 1."),
        sink=sink,
        cursor=cursor,
    )
    events = log_of(tmp_path)
    truth = asyncio.run(spans_with_requests(events, tmp_path / "store"))

    assert (code, errors) == (0, "")
    assert {span.span_id: span for span in sink.held} == truth
    # Two runs, each a run, a step, a model call and a check.
    assert len(truth) == promised_spans(events) == 8
    calls = [span.content for span in sink.held if span.kind == "model"]
    assert len(calls) == 2
    # The model is told when the message was sent, so its span shows that too.
    told_time = next(e for e in events if e.type == USER_MESSAGE).payload["told_time"]
    for call in calls:
        assert isinstance(call, ModelContent)
        assert call.not_shown is None
        assert call.messages[0].parts[0] == TextPart(f"[{told_time}]\nHello.")
    assert cursor_at(cursor) == events[-1].pos


def replies(screen: str) -> list[str]:
    return [line for line in screen.splitlines() if "Answer" in line]


def test_a_trace_store_down_for_the_whole_chat_is_told_once_and_changes_no_reply(
    tmp_path: Path,
) -> None:
    keyboard, cursor = Keyboard(), InMemoryTraceCursor()

    async def down(spans: Sequence[Span]) -> Failure | None:
        return DOWN

    sink = AnsweringSink(down)
    code, screen, errors = chat_with(
        tmp_path / "down",
        keyboard,
        session="sess-a",
        person=lambda shown: two_lines(
            shown, keyboard, "Spans are not", lambda: sink.exports >= 2
        ),
        sink=sink,
        cursor=cursor,
    )
    plain = Keyboard()
    _, plain_screen, _ = chat_with(
        tmp_path / "plain",
        plain,
        session="sess-a",
        person=lambda shown: two_lines(shown, plain, "Answer 1."),
    )

    assert (code, errors) == (0, "")
    assert screen.count(NOT_SENT.format(message=DOWN.message)) == 1
    assert replies(screen) == replies(plain_screen) == ["Answer 1.", "Answer 2."]
    # Two failed passes while the chat was open, and the last passes.
    assert sink.exports >= 3
    assert cursor_at(cursor) == 0


def test_a_failure_that_will_not_pass_is_told_once_and_ends_the_sending(
    tmp_path: Path,
) -> None:
    keyboard = Keyboard()
    fatal = Failure(kind="fatal", effect="unknown", message="Made up.", source="t")

    async def broken(spans: Sequence[Span]) -> Failure | None:
        return fatal

    sink = AnsweringSink(broken)
    code, screen, errors = chat_with(
        tmp_path,
        keyboard,
        person=lambda shown: two_lines(shown, keyboard, "Sending spans stopped"),
        sink=sink,
    )

    assert (code, errors) == (0, "")
    assert screen.count(SENDING_STOPPED.format(message="Made up.")) == 1
    assert "Answer 2." in screen
    # The task ended by itself, so the chat's end makes no last pass.
    assert sink.exports == 1


def test_a_projector_that_raises_is_logged_told_once_and_the_chat_goes_on(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    keyboard = Keyboard()

    async def raises(spans: Sequence[Span]) -> Failure | None:
        raise RuntimeError("a made-up bug")

    sink = AnsweringSink(raises)
    code, screen, errors = chat_with(
        tmp_path,
        keyboard,
        person=lambda shown: two_lines(shown, keyboard, "after an error"),
        sink=sink,
    )

    assert (code, errors) == (0, "")
    assert screen.count(PROJECTOR_RAISED) == 1
    assert "Answer 2." in screen
    assert sink.exports == 1
    [logged] = [r for r in caplog.records if r.name == "lamplighter.app.chat"]
    assert logged.levelname == "ERROR"
    assert logged.exc_info is not None
    assert "a made-up bug" in str(logged.exc_info[1])


def test_a_trace_store_that_hangs_holds_the_end_of_the_chat_2_seconds(
    tmp_path: Path,
) -> None:
    async def hangs(spans: Sequence[Span]) -> Failure | None:
        # Long enough to be seen, short enough not to stall the run.
        await asyncio.sleep(15)
        return None

    began = time.monotonic()
    code, screen, _ = chat_with(tmp_path, typed(b"Hello.\n"), sink=AnsweringSink(hangs))
    took = time.monotonic() - began

    assert code == 0
    assert "Answer 1." in screen
    assert 2.0 <= took < 6.0


def test_the_last_passes_run_with_the_handlers_in_place_and_the_store_open(
    tmp_path: Path,
) -> None:
    keyboard, ended = Keyboard(), threading.Event()
    endings = (signal.SIGINT, signal.SIGHUP, signal.SIGTERM)
    before = {ending: signal.getsignal(ending) for ending in endings}
    opened: list[Stores] = []
    seen: list[tuple[bool, bool]] = []
    kept = InMemoryTraceSink()

    async def down_until_the_end(spans: Sequence[Span]) -> Failure | None:
        if not ended.is_set():
            return DOWN
        handled = all(signal.getsignal(e) != before[e] for e in endings)
        try:
            readable = not isinstance(await opened[0].log.tail(0, 1), Failure)
        except Exception:
            readable = False
        seen.append((handled, readable))
        return await kept.export(spans, PLACE)

    def person(screen: Screen) -> None:
        keyboard.type(b"Hello.\n")
        screen.wait_for("Spans are not")
        ended.set()
        keyboard.close()

    code, _, errors = chat_with(
        tmp_path,
        keyboard,
        person=person,
        sink=AnsweringSink(down_until_the_end),
        opened=opened,
    )

    assert (code, errors) == (0, "")
    assert seen == [(True, True)]
    assert len(kept.held) == promised_spans(log_of(tmp_path)) > 0


def test_your_own_folder_reaches_the_front_and_each_skill_left_out_is_said(
    tmp_path: Path,
) -> None:
    skill = ReadSkill(
        "pdf-forms", "Made-up skill.", "Do the made-up thing.\n", (), (), ""
    )
    own = OwnContext(
        instructions="Answer in metric units.\n",
        skills=(skill,),
        refused=("The skill in skills/bad is left out: it has no description.",),
        files=(),
        tool_descriptions=(),
    )
    config = dataclasses.replace(config_in(tmp_path), own=own)
    seen: list[ModelRequest] = []

    def noted(request: ModelRequest) -> ScriptedReply:
        seen.append(request)
        return answers(request)

    code, _, errors = chat_with(
        tmp_path, typed(b"Hello.\n"), choose=noted, config=config
    )
    assert (code, errors) == (0, own.refused[0] + "\n")
    (request,) = seen
    texts = with_asking_rule(
        front_texts(
            config.run.system,
            own.instructions,
            (SkillEntry("pdf-forms", "Made-up skill."),),
        )
    )
    # The facts, which come last, name the model that answers.
    assert request.system[:-1] == texts[:-1]
    assert "- Models: The model answering now is " in request.system[-1]


@pytest.mark.parametrize(
    ("owner_text", "resets"),
    [
        (None, "It resets at 00:00 UTC."),
        (
            'v = 2\nzone = "Asia/Kolkata"\nday_follows_zone = true\n',
            "It resets at midnight, Asia/Kolkata time.",
        ),
    ],
)
def test_the_chat_keeps_the_count_of_the_day_s_runs(
    tmp_path: Path, owner_text: str | None, resets: str
) -> None:
    config = config_in(tmp_path)
    if owner_text is not None:
        store = Path(config.store.dir)
        store.mkdir(mode=0o700)
        (store / OWNER_FILE).write_text(owner_text)
    config = dataclasses.replace(
        config, service=dataclasses.replace(config.service, daily_runs=1)
    )
    keyboard = Keyboard()

    def person(screen: Screen) -> None:
        # Typed once the first prompt shows, so the screen has it whatever
        # the load on the machine.
        if screen.wait_for("> "):
            keyboard.type(b"Hello.\n")
        if screen.wait_for("Answer 1.\n> "):
            keyboard.type(b"Again.\n")
            screen.wait_for("daily_cap.]\n> ")
        keyboard.close()

    code, screen, errors = chat_with(tmp_path, keyboard, person=person, config=config)
    assert (code, errors) == (0, "")
    session = screen.splitlines()[0].removeprefix("Session ")
    capped = (
        "[Today's runs have reached your limit of 1, so this run did not start."
        f" {resets}]"
    )
    assert screen == (f"Session {session}\n> [model call 1]\nAnswer 1.\n> {capped}\n> ")


def test_a_socket_file_with_no_service_behind_it_leaves_the_chat_to_itself(
    short_tmp: Path,
) -> None:
    folder = short_tmp / "store"
    folder.mkdir(mode=0o700)
    # Left by a service that was killed: nothing answers there.
    (folder / SOCKET_FILE).write_bytes(b"")
    code, screen, errors = chat_with(short_tmp, typed(b"Hello.\n"))
    assert (code, errors) == (0, "")
    assert "Answer 1.\n" in screen


def test_a_chat_goes_to_the_service_when_one_answers_on_the_socket(
    short_tmp: Path,
) -> None:
    folder = short_tmp / "store"
    folder.mkdir(mode=0o700)
    listening = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listening.bind(str(folder / SOCKET_FILE))
    listening.listen(1)

    def service() -> None:
        # Refuses the link's hello, which shows the chat reached the service
        # first.
        connected, _ = listening.accept()
        with connected:
            hello = json.loads(connected.recv(65_536).split(b"\n")[0])
            refused = refusal("not_ready", "Made-up refusal.")
            connected.sendall(line_of(error(hello["id"], refused)))

    answering = threading.Thread(target=service)
    answering.start()
    try:
        code, screen, errors = chat_with(short_tmp, typed(b"Hello.\n"))
    finally:
        answering.join(CHAT_SECONDS)
        listening.close()
    assert (code, screen, errors) == (1, "", "Made-up refusal.\n")
    # The chat never opened the store itself.
    assert not (folder / "state.db").exists()


def _explores(request: ModelRequest) -> ScriptedReply:
    turn = assistant_turns(request)
    if EXPLORE_SYSTEM in request.system:
        return ScriptedReply((TextPart(text="Found it."),), "end", USAGE)
    if turn == 0:
        call = ToolCallPart(id="c1", name="explore", arguments={"task": "Look."})
        return ScriptedReply((call,), "tool_calls", USAGE)
    return ScriptedReply((TextPart(text="Answer 1."),), "end", USAGE)


def test_a_chat_run_can_start_an_explorer(tmp_path: Path) -> None:
    seen: list[ModelRequest] = []

    def noted(request: ModelRequest) -> ScriptedReply:
        seen.append(request)
        return _explores(request)

    code, _, errors = chat_with(tmp_path, typed(b"Hello.\n"), choose=noted)
    assert (code, errors) == (0, "")
    assert len([r for r in seen if EXPLORE_SYSTEM in r.system]) == 1
    assert "Found it." in str(seen[-1].messages[-1])


def _reads_a_site(request: ModelRequest) -> ScriptedReply:
    if READER_SYSTEM in request.system:
        return ScriptedReply((TextPart(text="Read it."),), "end", USAGE)
    if assistant_turns(request) == 0:
        arguments: JsonObject = {"task": "Look.", "site": "docs"}
        call = ToolCallPart(id="c1", name="read_pages", arguments=arguments)
        return ScriptedReply((call,), "tool_calls", USAGE)
    return ScriptedReply((TextPart(text="Answer 1."),), "end", USAGE)


def test_a_chat_run_can_start_a_reader_of_a_site(tmp_path: Path) -> None:
    seen: list[ModelRequest] = []
    starts: list[ChildStart] = []
    closed: list[str] = []

    def noted(request: ModelRequest) -> ScriptedReply:
        seen.append(request)
        return _reads_a_site(request)

    async def close() -> None:
        closed.append("reader")

    async def reader(start: ChildStart) -> OpenedChild | Failure:
        starts.append(start)
        return OpenedChild(StubTools(SystemClock()), close)

    settings = tmp_path / "settings" / "browser.toml"
    settings.parent.mkdir()
    settings.write_text(with_browser())
    browser = load_config(settings).browser
    config = dataclasses.replace(config_in(tmp_path), browser=browser)
    code, _, errors = chat_with(
        tmp_path, typed(b"Hello.\n"), choose=noted, config=config, reader=reader
    )
    assert (code, errors) == (0, "")
    # The reader was built for the site its parent named, let go of at its
    # end, and its report reached the parent.
    assert [start.settings["site"] for start in starts] == ["docs"]
    assert closed == ["reader"]
    assert "Read it." in str(seen[-1].messages[-1])


def test_main_builds_a_job_s_check_on_the_store_s_checks_folder(
    tmp_path: Path,
) -> None:
    config = config_in(tmp_path)
    Path(config.tools.work_dir).mkdir()
    checks = Path(config.store.dir) / "checks"
    checks.mkdir(parents=True)
    (checks / "notes-tidy.sh").write_bytes(b"#!/bin/sh\nexit 0\n")
    built = builtin_tooling(
        config, SystemClock(), closed_web(), SharedWorkFolder(config.tools.work_dir)
    )(InMemoryBlobStore(10))
    close_at_end(built.close)
    assert built.check is not None
    result = JobResult("s", "r", "Done.", (), (), "notes", 0)
    # The file there is read and hashed before anything runs, so another
    # hash and another name each say what they found in that folder.
    changed = asyncio.run(built.check.run(CheckRef("notes-tidy", "a" * 64), result))
    gone = asyncio.run(built.check.run(CheckRef("csv-total", "a" * 64), result))
    assert [verdict.evidence[0].text for verdict in (changed, gone)] == [
        "The check changed after this occurrence was claimed.",
        "The check csv-total is not there.",
    ]


def a_brief(session: str) -> Inbound:
    return Inbound(
        channel=JOBS_CHANNEL,
        native_id="notes@2026-11-30T07:40:00Z",
        conversation=session,
        sender=Sender(id="jobs", verified=True),
        kind="message",
        text="Read my made-up notes.",
        sent_at=AT,
        received_at=AT,
    )


def waiting(*rows: Inbound) -> Callable[[Saved], Coroutine[Any, Any, None]]:
    async def put(saved: Saved) -> None:
        for row in rows:
            assert await saved.inbox.accept(row) is not None

    return put


def test_a_chat_leaves_a_job_s_waiting_brief_to_the_service(tmp_path: Path) -> None:
    fill(tmp_path, waiting(a_brief("sess-j")))
    code, _, errors = chat_with(tmp_path, typed(b"Hello.\n"), session="sess-j")
    assert (code, errors) == (1, JOB_RUN_WAITS + "\n")
    # Nothing was started: the brief waits for the service.
    connection = open_database(tmp_path / "store" / "state.db", 5.0)
    assert not isinstance(connection, Failure)
    try:
        events = asyncio.run(SqliteEventLog(connection, {}, 10_000).read("sess-j", 0))
        pending = asyncio.run(SqliteInbox(connection, 10_000).pending())
    finally:
        connection.close()
    assert events == ()
    assert not isinstance(pending, Failure) and len(pending) == 1


@pytest.mark.parametrize(
    "row",
    [a_brief("sess-other"), inbound("n1", "Hello.", "sess-j")],
    ids=["a brief in another session", "your own line in this one"],
)
def test_only_a_brief_in_this_session_holds_a_chat_back(
    tmp_path: Path, row: Inbound
) -> None:
    fill(tmp_path, waiting(row))
    code, _, errors = chat_with(tmp_path, typed(b""), session="sess-j")
    assert JOB_RUN_WAITS not in errors
    assert code == 0


@pytest.mark.parametrize(
    "owner_text",
    [
        "v = 2\nkeep_here = true\n",
        # A file that does not read may be one that had it on.
        "not toml [",
    ],
)
def test_the_chat_keeps_all_work_on_this_mac_when_your_settings_say_so(
    tmp_path: Path, owner_text: str
) -> None:
    config = config_in(tmp_path)
    store = Path(config.store.dir)
    store.mkdir(mode=0o700)
    (store / OWNER_FILE).write_text(owner_text)
    code, _, _ = chat_with(tmp_path, typed(b"Hello.\n"), config=config)
    assert code == 0
    routes = [
        event.payload for event in every_event(store) if event.type == "route_decided"
    ]
    assert [(route["route_id"], route["kept_here"]) for route in routes] == [
        ("private", True)
    ]
