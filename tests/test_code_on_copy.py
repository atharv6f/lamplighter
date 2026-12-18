"""`lamplighter code --workspace`: a coding chat, on a new session, in an existing copy.

The command runs against a scripted link, and the whole service runs
with coding on, as the code command's own tests do.
"""

import asyncio
import dataclasses
import io
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from lamplighter.adapters import CountingIds, OwnerSocketClient, TerminalChannel
from lamplighter.adapters.in_memory import InMemoryWorkspace
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app import main as main_module
from lamplighter.app.chat import PRIVATE_LINE
from lamplighter.app.code_commands import (
    NO_SERVICE,
    CodeParts,
    code_on_copy,
    start_coding,
)
from lamplighter.app.link.code_starts import NO_COPY
from lamplighter.app.link_chat import NOT_PRIVATE as NOT_PRIVATE_SESSION
from lamplighter.app.main import main
from lamplighter.app.service import run_service
from lamplighter.ports import (
    Failure,
    WorkspaceAsk,
    WorkspaceHandle,
    WorkspaceInfo,
    from_stored,
    owner_wire,
    session_workspace_id,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import CodeCarryOnParams, LinkHelloReturns
from tests.config_kit import put_in_use
from tests.fake_clock import FakeClock
from tests.footer_kit import passed_in_copy
from tests.owner_link.greeted import HELLO
from tests.service_kit import ended, served, stop_politely, until, wired_to_watch
from tests.terminal_kit import Keyboard, Screen
from tests.test_code_command import parts_on
from tests.test_coding_parts import coding_on, runs_started
from tests.test_link_chat import ScriptedLink, at_terminal, params_of, with_link
from tests.test_store_commands import settings_for
from tests.workspace_kit import CODE_RULES, REPOS, code_request

ONE = "w" + "1" * 16
TWO = "w" + "2" * 16
AT = "2026-11-26T07:30:00.000Z"
WAIT_S = 5.0


def made_copy(folder: Path) -> InMemoryWorkspace:
    """A workspace with one copy of the made-up repository, made as ONE."""
    workspace = InMemoryWorkspace(folder, REPOS, {"shop": CODE_RULES})
    made = asyncio.run(workspace.create(ONE, code_request(), AT))
    assert isinstance(made, WorkspaceHandle), made
    return workspace


class UnlistedWorkspace(InMemoryWorkspace):
    """A workspace whose list cannot be read."""

    async def workspaces(self) -> tuple[WorkspaceInfo, ...] | Failure:
        return Failure(
            kind="unavailable", effect="none", message="Made-up list.", source="t"
        )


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
        wired_to_watch(served(short_tmp, paired=False)), tmp_path / "copies"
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
    made = wired_to_watch(served(short_tmp))
    path = made.folder / SOCKET_FILE

    async def play() -> tuple[str, str] | None:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(path.exists, "open its socket")
        answer = await first_answer(path)
        stop_politely()
        assert await ended(running) == 0
        return answer

    assert asyncio.run(play()) == ("no_such", NO_COPY)


async def first_answer(path: Path) -> tuple[str, str] | None:
    """Ask the link to carry ONE on, and give the refusal's reason and words."""
    client = OwnerSocketClient(path)
    try:
        assert isinstance(await client.hello(HELLO), LinkHelloReturns)
        ask = CodeCarryOnParams(
            workspace=ONE, private=False, text="Carry on.", request_id="carry-one"
        )
        answer = await client.act("code.carry_on", owner_wire.to_wire(ask))
    finally:
        await client.close()
    if not isinstance(answer, Refusal):
        return None
    return answer.reason, answer.message.text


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
