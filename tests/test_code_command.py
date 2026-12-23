"""The code command: a coding chat on a new session, through the running service.

The command's tests play its calls against a scripted link, or run the
whole service in the test's loop, with coding on, and type at a terminal
held in memory.
"""

import asyncio
import io
from functools import partial
from pathlib import Path

import pytest

from lamplighter.adapters import CountingIds, TerminalChannel
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app import main as main_module
from lamplighter.app.chat import PRIVATE_LINE
from lamplighter.app.code_commands import (
    NO_SERVICE,
    CodeParts,
    start_coding,
)
from lamplighter.app.link_chat import ChatTalk, chat_over_link
from lamplighter.app.main import main
from lamplighter.app.service import run_service
from lamplighter.core import MAC_CHANNEL, NO_CODE_SETTINGS
from lamplighter.ports import (
    WorkspaceAsk,
    WorkspaceRequest,
    from_stored,
    session_id_for,
    session_workspace_id,
)
from lamplighter.ports.owner_link import refusal
from scripts.measure.own_settings import without_coding
from tests.config_kit import put_in_use
from tests.fake_clock import FakeClock
from tests.footer_kit import passed_in_copy
from tests.service_kit import ended, served, stop_politely, until, wired_to_watch
from tests.terminal_kit import Keyboard, Screen
from tests.test_coding_parts import coding_on, runs_started
from tests.test_link_chat import ScriptedLink, params_of, with_link
from tests.test_store_commands import settings_for

WAIT_S = 5.0


def parts_on(
    path: Path, keyboard: Keyboard, screen: Screen, errors: io.StringIO
) -> CodeParts:
    """The code command's parts on a keyboard pipe and a screen in memory."""
    clock, ids = FakeClock(), CountingIds()

    def terminal(session_id: str) -> TerminalChannel:
        return TerminalChannel(session_id, clock, ids, keyboard.reader, screen)

    return CodeParts(path, terminal, screen, errors, lambda question: None, ids)


def test_with_no_service_the_code_command_is_refused(short_tmp: Path) -> None:
    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    parts = parts_on(short_tmp / SOCKET_FILE, keyboard, screen, errs)
    try:
        assert asyncio.run(start_coding("shop", None, False, parts)) == 1
    finally:
        keyboard.done()
    assert errs.getvalue() == f"{NO_SERVICE}\n"
    assert screen.getvalue() == ""


def test_the_command_asks_for_its_base_and_a_private_session(
    short_tmp: Path,
) -> None:
    link = ScriptedLink()
    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()

    async def scene(path: Path) -> None:
        parts = parts_on(path, keyboard, screen, errs)
        coding = asyncio.ensure_future(start_coding("shop", "main", True, parts))
        await until(lambda: screen.getvalue().endswith("> "), "show the prompt")
        keyboard.type(b"Add a discount.\n")
        await until(lambda: link.calls() == ["code.start"], "start")
        keyboard.close()
        assert await asyncio.wait_for(coding, WAIT_S) == 0

    try:
        with_link(short_tmp, link, scene)
    finally:
        keyboard.done()
    (start,) = params_of(link, "code.start")
    session = session_id_for(MAC_CHANNEL, str(start["request_id"]))
    assert {key: start[key] for key in ("repos", "base", "private", "text")} == {
        "repos": ["shop"],
        "base": "main",
        "private": True,
        "text": "Add a discount.",
    }
    assert screen.getvalue() == f"{PRIVATE_LINE}\n> Session {session}\n"


def test_a_start_the_service_refuses_is_said_and_the_next_line_tries_again(
    short_tmp: Path,
) -> None:
    unknown = refusal("no_such_repo", "No repository named shop is set up.")
    link = ScriptedLink(answers={"code.start": unknown})
    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()

    async def scene(path: Path) -> None:
        parts = parts_on(path, keyboard, screen, errs)
        coding = asyncio.ensure_future(start_coding("shop", None, False, parts))
        keyboard.type(b"Add a discount.\n")
        await until(lambda: screen.getvalue().endswith("set up.]\n> "), "refuse")
        keyboard.type(b"Add it again.\n")
        await until(lambda: len(link.calls()) == 2, "try again")
        keyboard.close()
        assert await asyncio.wait_for(coding, WAIT_S) == 0

    try:
        with_link(short_tmp, link, scene)
    finally:
        keyboard.done()
    assert link.calls() == ["code.start", "code.start"]
    assert "Session " not in screen.getvalue()


def test_main_hands_the_repository_base_and_privacy_to_the_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = settings_for(tmp_path)
    put_in_use(settings)
    asked: list[tuple[str, str | None, bool, Path]] = []

    async def coding(
        repo: str, base: str | None, private: bool, parts: CodeParts
    ) -> int:
        asked.append((repo, base, private, parts.socket))
        return 0

    monkeypatch.setattr(main_module, "start_coding", coding)
    argv = ["--config", str(settings), "code", "shop"]
    assert main([*argv, "--base", "main", "--private"]) == 0
    assert main(argv) == 0
    socket = tmp_path / "store" / SOCKET_FILE
    assert asked == [("shop", "main", True, socket), ("shop", None, False, socket)]


def test_main_refuses_the_code_command_with_no_service(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = settings_for(tmp_path)
    put_in_use(settings)
    assert main(["--config", str(settings), "code", "shop", "--base", "main"]) == 1
    assert capsys.readouterr().err.endswith(f"{NO_SERVICE}\n")


def test_the_code_command_works_in_a_copy_through_the_running_service(
    short_tmp: Path, tmp_path: Path
) -> None:
    made = coding_on(
        wired_to_watch(served(short_tmp, paired=False)), tmp_path / "copies"
    ).served
    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    parts = parts_on(made.folder / SOCKET_FILE, keyboard, screen, errs)

    async def play() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(parts.socket.exists, "open its socket")
        coding = asyncio.ensure_future(start_coding("shop", None, False, parts))
        await until(lambda: screen.getvalue().endswith("> "), "show the prompt")
        keyboard.type(b"Add a discount.\n")
        shown = "this snapshot.]\n> "
        await until(lambda: shown in screen.getvalue(), "answer")
        keyboard.close()
        code = await asyncio.wait_for(coding, WAIT_S)
        stop_politely()
        assert await ended(running) == 0
        return code

    try:
        assert asyncio.run(play()) == 0
    finally:
        keyboard.done()
    session = screen.getvalue().splitlines()[0].removeprefix("> Session ")
    copy = session_workspace_id(session)
    assert screen.getvalue() == (
        f"> Session {session}\n[model call 1]\n{passed_in_copy('Answer 1.', copy)}\n> "
    )
    assert errs.getvalue() == ""
    (started,) = runs_started(made.folder)
    assert started.session_id == session
    asked = from_stored(WorkspaceAsk, started.payload["asked"])
    assert asked == WorkspaceAsk(
        session_workspace_id(session),
        WorkspaceRequest("shop", None, None, "code", None, False, True, None),
    )


def test_a_chat_on_a_coding_session_at_work_gets_no_prompt_until_its_answer(
    short_tmp: Path, tmp_path: Path
) -> None:
    made = coding_on(
        wired_to_watch(served(short_tmp, paired=False, held=True)), tmp_path / "copies"
    ).served
    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    parts = parts_on(made.folder / SOCKET_FILE, keyboard, screen, errs)
    again, later, later_errs = Keyboard(), Screen(), io.StringIO()
    made_for: list[str] = []
    clock, ids = FakeClock(), CountingIds()

    def terminal(session_id: str) -> TerminalChannel:
        # Made once the service has said the chat is attached.
        made_for.append(session_id)
        return TerminalChannel(session_id, clock, ids, again.reader, later)

    async def play() -> int | None:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(parts.socket.exists, "open its socket")
        coding = asyncio.ensure_future(start_coding("shop", None, False, parts))
        await until(lambda: screen.getvalue().endswith("> "), "show the prompt")
        keyboard.type(b"Add a discount.\n")
        # The first chat leaves once its line is saved, with the run held.
        keyboard.close()
        assert await asyncio.wait_for(coding, WAIT_S) == 0
        await until(lambda: made.model.begun == 1, "call the model")
        session = screen.getvalue().splitlines()[0].removeprefix("> Session ")
        chatting = asyncio.ensure_future(
            chat_over_link(
                parts.socket,
                session,
                False,
                ChatTalk(
                    partial(terminal, session),
                    later,
                    later_errs,
                    CountingIds("c").new_id,
                ),
            )
        )
        await until(lambda: made_for == [session], "attach")
        # The coding lane is carrying the session on, so no prompt comes
        # now: the screen below holds only the one after the answer.
        made.model.release()
        shown = "this snapshot.]\n> "
        await until(lambda: shown in later.getvalue(), "answer")
        again.close()
        code = await asyncio.wait_for(chatting, WAIT_S)
        stop_politely()
        assert await ended(running) == 0
        return code

    try:
        assert asyncio.run(play()) == 0
    finally:
        keyboard.done()
        again.done()
    session = screen.getvalue().splitlines()[0].removeprefix("> Session ")
    copy = session_workspace_id(session)
    assert later.getvalue() == f"{passed_in_copy('Answer 1.', copy)}\n> "


def test_main_refuses_code_list_with_a_base_or_with_no_code_settings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = settings_for(tmp_path)
    settings.write_text(without_coding(settings.read_text()))
    put_in_use(settings)
    argv = ["--config", str(settings), "code", "list"]
    assert main([*argv, "--private"]) == 2
    assert main([*argv, "--base", "main"]) == 2
    said = "lamplighter code list takes no --base or --private.\n"
    assert capsys.readouterr().err == said * 2
    assert main(argv) == 1
    assert capsys.readouterr().err == f"{NO_CODE_SETTINGS}\n"
