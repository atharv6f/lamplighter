"""`lamplighter code --workspace`: a coding chat, on a new session, in an existing copy.

The service's check of the copy runs on a workspace in memory. The link
and the command run against the socket's test link, and the whole
service runs with coding on, as the code command's own tests do.
"""

import asyncio
import dataclasses
import io
import json
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from lamplighter.adapters import CountingIds, TerminalChannel
from lamplighter.adapters.in_memory import InMemoryWorkspace
from lamplighter.adapters.socket_terminal import SOCKET_FILE
from lamplighter.app import main as main_module
from lamplighter.app.chat import PRIVATE_LINE
from lamplighter.app.code_commands import (
    NO_SERVICE,
    CodeParts,
    code_on_copy,
    start_coding,
)
from lamplighter.app.link_chat import NOT_PRIVATE as NOT_PRIVATE_SESSION
from lamplighter.app.main import main
from lamplighter.app.service import run_service
from lamplighter.app.service_code_on import (
    BAD_ID,
    DISCARDED,
    HELD,
    NOT_MADE,
    NOT_PRIVATE,
    PRIVATE,
    RUNS_NOT_READ,
    UNFINISHED,
    copy_ask,
)
from lamplighter.app.terminal_link import CODING_NOT_PRIVATE, OTHER_VERSION
from lamplighter.core import NO_CODE_SETTINGS
from lamplighter.core import worker as worker_module
from lamplighter.core.recovery import unfinished_work
from lamplighter.ports import (
    EffectLedger,
    EventLog,
    Failure,
    JsonValue,
    WorkspaceAsk,
    WorkspaceHandle,
    WorkspaceInfo,
    from_stored,
    session_workspace_id,
)
from tests.config_kit import put_in_use
from tests.fake_clock import FakeClock
from tests.footer_kit import passed_in_copy
from tests.played_service import FRAME_BYTES, write
from tests.service_kit import ended, served, stop_politely, until, wired_as_main
from tests.terminal_kit import Keyboard, Screen
from tests.test_code_command import parts_on
from tests.test_coding_parts import coding_on, runs_started
from tests.test_link_chat import ScriptedLink, at_terminal, params_of, with_link
from tests.test_socket_terminal import Served, connect, scene
from tests.test_store_commands import settings_for
from tests.workspace_kit import CODE_RULES, REPOS, code_request

ONE = "w" + "1" * 16
TWO = "w" + "2" * 16
AT = "2026-11-26T07:30:00.000Z"
WAIT_S = 5.0
type Frame = dict[str, JsonValue]


def made_copy(folder: Path) -> InMemoryWorkspace:
    """A workspace with one copy of the made-up repository, made as ONE."""
    workspace = InMemoryWorkspace(folder, REPOS, {"shop": CODE_RULES})
    made = asyncio.run(workspace.create(ONE, code_request(), AT))
    assert isinstance(made, WorkspaceHandle), made
    return workspace


def asked(
    workspace: InMemoryWorkspace,
    workspace_id: str = ONE,
    private: bool = False,
    holders: dict[str, str] | None = None,
) -> WorkspaceAsk | str:
    """The service's answer to a new session's ask for the copy."""
    held = {} if holders is None else holders
    return asyncio.run(copy_ask(workspace, held, workspace_id, private))


def test_a_ready_copy_is_asked_for_with_the_request_in_its_record(
    tmp_path: Path,
) -> None:
    workspace = made_copy(tmp_path)
    assert asked(workspace) == WorkspaceAsk(ONE, code_request())
    # A run of another copy holds nothing of this one.
    assert asked(workspace, holders={TWO: "sess-other"}) == WorkspaceAsk(
        ONE, code_request()
    )


def test_a_copy_that_is_not_ready_is_refused(tmp_path: Path) -> None:
    workspace = made_copy(tmp_path)
    assert asked(workspace, "../records/x") == BAD_ID.format(
        workspace_id="../records/x"
    )
    assert asked(workspace, TWO) == NOT_MADE.format(workspace_id=TWO)
    # A folder no create finished has no record, and so no request.
    (tmp_path / "copies" / TWO).mkdir(parents=True)
    assert asked(workspace, TWO) == UNFINISHED.format(workspace_id=TWO)
    assert asyncio.run(workspace.discard(ONE)) is None
    assert asked(workspace) == DISCARDED.format(workspace_id=ONE)


def test_a_private_copy_is_only_for_a_private_session(tmp_path: Path) -> None:
    workspace = made_copy(tmp_path)
    assert asyncio.run(workspace.mark_private(ONE)) is None
    assert asked(workspace) == PRIVATE.format(workspace_id=ONE)
    assert asked(workspace, private=True) == WorkspaceAsk(ONE, code_request())


def test_a_private_session_is_refused_a_copy_that_is_not_private(
    tmp_path: Path,
) -> None:
    # Its runs would mark the copy private for good, and so its other
    # sessions too.
    workspace = made_copy(tmp_path)
    assert asked(workspace, private=True) == NOT_PRIVATE.format(workspace_id=ONE)
    assert asked(workspace) == WorkspaceAsk(ONE, code_request())


def test_a_copy_an_open_run_holds_is_refused(tmp_path: Path) -> None:
    workspace = made_copy(tmp_path)
    held = HELD.format(workspace_id=ONE, session_id="sess-coding")
    assert asked(workspace, holders={ONE: "sess-coding"}) == held


class UnlistedWorkspace(InMemoryWorkspace):
    """A workspace whose list cannot be read."""

    async def workspaces(self) -> tuple[WorkspaceInfo, ...] | Failure:
        return Failure(
            kind="unavailable", effect="none", message="Made-up list.", source="t"
        )


def test_a_list_that_cannot_be_read_is_said(tmp_path: Path) -> None:
    workspace = UnlistedWorkspace(tmp_path, REPOS, {"shop": CODE_RULES})
    assert asked(workspace) == "Made-up list."


def code_on(**changed: JsonValue) -> Frame:
    """Give a `code_on` frame for the copy ONE, with `changed` in it."""
    frame: Frame = {"v": 1, "type": "code_on", "workspace": ONE, "private": False}
    frame.update(changed)
    return frame


def test_the_link_attaches_a_new_session_whose_first_line_asks_for_the_copy(
    short_tmp: Path,
) -> None:
    served_link = Served(short_tmp)
    served_link.copy = WorkspaceAsk(ONE, code_request())

    async def play() -> None:
        chat = await connect(served_link)
        await chat.write(code_on(private=True))
        answer = await chat.read()
        assert answer is not None and answer["type"] == "attached"
        assert answer["lines"] == [PRIVATE_LINE]
        session = answer["session"]
        assert await chat.read() == {"type": "prompt"}
        for native_id, text in (("line-1", "Go on."), ("line-2", "And then.")):
            await chat.write({"type": "line", "id": native_id, "text": text})
            assert await chat.read() == {"type": "ack", "id": native_id}
        first, second = await served_link.pending()
        assert first.conversation == session
        assert first.private
        assert first.workspace == WorkspaceAsk(ONE, code_request())
        assert second.workspace is None

    scene(served_link, play())
    assert served_link.copy_asks == [(ONE, True)]


def test_the_link_says_why_the_copy_cannot_be_had(short_tmp: Path) -> None:
    served_link = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served_link)
        await chat.write(code_on())
        assert await chat.read() == {
            "type": "refused",
            "text": "Made-up refusal of the copy.",
        }
        assert await chat.read() is None

    scene(served_link, play())
    assert served_link.copy_asks == [(ONE, False)]
    assert asyncio.run(served_link.pending()) == []


def test_a_coding_session_is_not_made_private_when_carried_on(
    short_tmp: Path,
) -> None:
    # Its first line, still waiting for its run, asks for the copy.
    served_link = Served(short_tmp)
    served_link.copy = WorkspaceAsk(ONE, code_request())

    async def play() -> None:
        chat = await connect(served_link)
        await chat.write(code_on())
        answer = await chat.read()
        assert answer is not None and answer["type"] == "attached"
        session = answer["session"]
        assert isinstance(session, str)
        assert await chat.read() == {"type": "prompt"}
        await chat.write({"type": "line", "id": "line-1", "text": "Go on."})
        assert await chat.read() == {"type": "ack", "id": "line-1"}
        chat.writer.close()
        while served_link.link.channel_of(session) is not None:
            await asyncio.sleep(0.001)
        again = await connect(served_link)
        assert await again.hello(session, private=True) == {
            "type": "refused",
            "text": CODING_NOT_PRIVATE.format(id=session),
        }
        assert await again.read() is None
        # Carried on as it is, it attaches.
        last = await connect(served_link)
        attached = await last.hello(session)
        assert attached is not None and attached["type"] == "attached"
        assert attached["lines"] == []

    scene(served_link, play())


def test_a_private_coding_session_is_carried_on_as_private(short_tmp: Path) -> None:
    # Its first line, still waiting for its run, is private, so its run
    # will be.
    served_link = Served(short_tmp)
    served_link.copy = WorkspaceAsk(ONE, code_request())

    async def play() -> None:
        chat = await connect(served_link)
        await chat.write(code_on(private=True))
        answer = await chat.read()
        assert answer is not None and answer["type"] == "attached"
        session = answer["session"]
        assert isinstance(session, str)
        assert await chat.read() == {"type": "prompt"}
        await chat.write({"type": "line", "id": "line-1", "text": "Go on."})
        assert await chat.read() == {"type": "ack", "id": "line-1"}
        chat.writer.close()
        while served_link.link.channel_of(session) is not None:
            await asyncio.sleep(0.001)
        for private in (True, False):
            again = await connect(served_link)
            attached = await again.hello(session, private=private)
            assert attached is not None and attached["type"] == "attached"
            assert attached["lines"] == [PRIVATE_LINE]
            again.writer.close()
            while served_link.link.channel_of(session) is not None:
                await asyncio.sleep(0.001)

    scene(served_link, play())


def test_a_chat_that_is_not_coding_may_be_made_private(short_tmp: Path) -> None:
    served_link = Served(short_tmp)
    served_link.copy = WorkspaceAsk(ONE, code_request())

    async def play() -> None:
        # Another session's first line waits, asking for a copy.
        coding = await connect(served_link)
        await coding.write(code_on())
        answer = await coding.read()
        assert answer is not None and answer["type"] == "attached"
        assert await coding.read() == {"type": "prompt"}
        await coding.write({"type": "line", "id": "line-0", "text": "Go on."})
        assert await coding.read() == {"type": "ack", "id": "line-0"}
        chat = await connect(served_link)
        answer = await chat.hello(None)
        assert answer is not None and answer["type"] == "attached"
        session = answer["session"]
        assert isinstance(session, str)
        assert await chat.read() == {"type": "prompt"}
        await chat.write({"type": "line", "id": "line-1", "text": "Hello."})
        assert await chat.read() == {"type": "ack", "id": "line-1"}
        chat.writer.close()
        while served_link.link.channel_of(session) is not None:
            await asyncio.sleep(0.001)
        again = await connect(served_link)
        attached = await again.hello(session, private=True)
        assert attached is not None and attached["type"] == "attached"
        assert attached["lines"] == [PRIVATE_LINE]

    scene(served_link, play())


@pytest.mark.parametrize(
    "ask",
    [
        code_on(workspace=7),
        code_on(private="yes"),
        code_on(made_up=1),
        {key: value for key, value in code_on().items() if key != "private"},
    ],
)
def test_a_code_on_ask_that_does_not_read_is_closed_with_no_answer(
    short_tmp: Path, ask: Frame
) -> None:
    served_link = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served_link)
        await chat.write(ask)
        assert await chat.read() is None

    scene(served_link, play())
    assert served_link.copy_asks == []


def test_a_code_on_ask_of_another_version_is_refused(short_tmp: Path) -> None:
    served_link = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served_link)
        await chat.write(code_on(v=2, more=1))
        assert await chat.read() == {"type": "refused", "text": OTHER_VERSION}

    scene(served_link, play())
    assert served_link.copy_asks == []


def test_the_command_sends_the_copy_and_the_privacy(short_tmp: Path) -> None:
    link = ScriptedLink()
    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()

    async def scene(path: Path) -> None:
        parts = parts_on(path, keyboard, screen, errs)
        coding = asyncio.ensure_future(code_on_copy(ONE, True, parts))
        keyboard.type(b"Add a discount.\n")
        await until(lambda: link.calls() == ["code.carry_on"], "carry on")
        keyboard.close()
        assert await asyncio.wait_for(coding, WAIT_S) == 0

    try:
        with_link(short_tmp, link, scene)
    finally:
        keyboard.done()
    (carried,) = params_of(link, "code.carry_on")
    assert {key: carried[key] for key in ("workspace", "private", "text")} == {
        "workspace": ONE,
        "private": True,
        "text": "Add a discount.",
    }
    assert screen.getvalue().startswith(f"{PRIVATE_LINE}\n> Session ")


def test_with_no_service_the_copy_command_is_refused(short_tmp: Path) -> None:
    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    parts = parts_on(short_tmp / SOCKET_FILE, keyboard, screen, errs)
    try:
        assert asyncio.run(code_on_copy(ONE, False, parts)) == 1
    finally:
        keyboard.done()
    assert errs.getvalue() == f"{NO_SERVICE}\n"


async def one_chat(
    path: Path, start: Callable[[CodeParts], Awaitable[int]], lines: str
) -> str:
    """Type one line in a chat that `start` begins, and give what it showed.

    Each terminal's typed lines take their ids from its own count, and the
    service keeps one line for each id, so each chat counts with its own
    prefix, `lines`, as two real terminals never give the same id.
    """
    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    ids = CountingIds(lines)

    def terminal(session_id: str) -> TerminalChannel:
        return TerminalChannel(session_id, FakeClock(), ids, keyboard.reader, screen)

    parts = dataclasses.replace(
        parts_on(path, keyboard, screen, errs), terminal=terminal, ids=ids
    )
    try:
        coding = asyncio.ensure_future(start(parts))
        await until(lambda: screen.getvalue().endswith("> "), "prompt")
        keyboard.type(b"Add a discount.\n")
        await until(lambda: "snapshot.]\n> " in screen.getvalue(), "answer")
        keyboard.close()
        assert await asyncio.wait_for(coding, WAIT_S) == 0
    finally:
        keyboard.done()
    assert errs.getvalue() == ""
    return screen.getvalue()


def test_a_new_session_carries_a_copy_on_through_the_running_service(
    short_tmp: Path, tmp_path: Path
) -> None:
    made = coding_on(
        wired_as_main(served(short_tmp, paired=False)), tmp_path / "copies"
    ).served
    path = made.folder / SOCKET_FILE
    again = at_terminal()

    async def play() -> tuple[str, str]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(path.exists, "open its socket")
        first = await one_chat(
            path, lambda parts: start_coding("shop", None, False, parts), "first"
        )
        copy = session_workspace_id(first.splitlines()[0].removeprefix("> Session "))
        second = await one_chat(
            path, lambda parts: code_on_copy(copy, False, parts), "second"
        )
        # Made private, the first session would mark the copy private for
        # good, and the second with it.
        first_session = first.splitlines()[0].removeprefix("> Session ")
        try:
            assert await again.chat(path, first_session, private=True) == 1
        finally:
            again.keyboard.done()
        said = NOT_PRIVATE_SESSION.format(id=first_session)
        assert again.errors.getvalue() == f"{said}\n"
        stop_politely()
        assert await ended(running) == 0
        return first, second

    first, second = asyncio.run(play())
    session = first.splitlines()[0].removeprefix("> Session ")
    later = second.splitlines()[0].removeprefix("> Session ")
    copy = session_workspace_id(session)
    assert later != session
    # The new session works in the first session's copy, not one of its
    # own, and the fake model counts its calls from one again.
    assert second == (
        f"> Session {later}\n[model call 1]\n{passed_in_copy('Answer 1.', copy)}\n> "
    )
    started = runs_started(made.folder)
    assert [run.session_id for run in started] == [session, later]
    asks = [from_stored(WorkspaceAsk, run.payload["asked"]) for run in started]
    assert asks[0] == asks[1]
    assert asks[1].workspace_id == copy


def test_the_running_service_refuses_the_copy_with_coding_off(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    path = made.folder / SOCKET_FILE

    async def play() -> object:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(path.exists, "open its socket")
        answer = await first_answer(path)
        stop_politely()
        assert await ended(running) == 0
        return answer

    assert asyncio.run(play()) == {"type": "refused", "text": NO_CODE_SETTINGS}


async def first_answer(path: Path) -> object:
    """Send a `code_on` frame for ONE, and give the service's first answer."""
    reader, writer = await asyncio.open_unix_connection(path, limit=FRAME_BYTES)
    try:
        write(writer, code_on())
        await writer.drain()
        line = await asyncio.wait_for(reader.readline(), WAIT_S)
    finally:
        writer.close()
    return json.loads(line) if line else None


def test_the_copy_is_refused_until_the_open_runs_are_noted(
    short_tmp: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = coding_on(served(short_tmp, paired=False), tmp_path / "copies").served
    noting = asyncio.Event()

    async def held_back(log: EventLog, ledger: EffectLedger) -> object:
        await noting.wait()
        return await unfinished_work(log, ledger)

    monkeypatch.setattr(worker_module, "unfinished_work", held_back)
    path = made.folder / SOCKET_FILE

    async def play() -> object:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(path.exists, "open its socket")
        answer = await first_answer(path)
        noting.set()
        stop_politely()
        assert await ended(running) == 0
        return answer

    assert asyncio.run(play()) == {"type": "refused", "text": RUNS_NOT_READ}


@pytest.mark.parametrize(
    ("words", "said"),
    [
        (["shop", "--workspace", ONE], "takes only --private"),
        (["diff", ONE, "--workspace", ONE], "takes only --private"),
        (["--workspace", ONE, "--base", "main"], "takes only --private"),
        ([], "needs a repository's name, list, diff, discard, or --workspace ID."),
    ],
)
def test_main_refuses_words_that_do_not_fit_a_copy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], words: list[str], said: str
) -> None:
    settings = settings_for(tmp_path)
    put_in_use(settings)
    assert main(["--config", str(settings), "code", *words]) == 2
    assert said in capsys.readouterr().err


def test_main_hands_the_copy_and_the_privacy_to_the_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = settings_for(tmp_path)
    put_in_use(settings)
    handed: list[tuple[str, bool, Path]] = []

    async def coding(workspace_id: str, private: bool, parts: CodeParts) -> int:
        handed.append((workspace_id, private, parts.socket))
        return 0

    monkeypatch.setattr(main_module, "code_on_copy", coding)
    argv = ["--config", str(settings), "code", "--workspace", ONE]
    assert main([*argv, "--private"]) == 0
    assert main(argv) == 0
    socket = tmp_path / "store" / SOCKET_FILE
    assert handed == [(ONE, True, socket), (ONE, False, socket)]
