"""The review command: a review of a pull request on a new session, through the service.

The command's tests play its calls against a scripted link, as the code
command's do, or run the whole service with coding on.
"""

import asyncio
import io
from pathlib import Path

import pytest

from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app import main as main_module
from lamplighter.app.code_commands import NO_SERVICE, CodeParts, start_review
from lamplighter.app.link.code_starts import NO_GITHUB as NO_GITHUB_NAME
from lamplighter.app.main import main
from lamplighter.app.service import run_service
from lamplighter.ports import JsonValue
from lamplighter.ports.owner_link import refusal as refused_with
from tests.config_kit import put_in_use
from tests.service_kit import ended, served, stop_politely, until, wired_to_watch
from tests.terminal_kit import Keyboard, Screen
from tests.test_code_command import WAIT_S, parts_on
from tests.test_coding_parts import coding_on
from tests.test_link_chat import ScriptedLink, params_of, with_link
from tests.test_store_commands import settings_for

type Frame = dict[str, JsonValue]


def test_with_no_service_the_review_command_is_refused(short_tmp: Path) -> None:
    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    parts = parts_on(short_tmp / SOCKET_FILE, keyboard, screen, errs)
    try:
        assert asyncio.run(start_review("shop", 42, None, parts)) == 1
    finally:
        keyboard.done()
    assert errs.getvalue() == f"{NO_SERVICE}\n"
    assert screen.getvalue() == ""


def test_the_command_starts_the_review_and_talks_to_its_session(
    short_tmp: Path,
) -> None:
    link = ScriptedLink()
    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()

    async def scene(path: Path) -> None:
        parts = parts_on(path, keyboard, screen, errs)
        reviewing = asyncio.ensure_future(start_review("shop", 42, "release", parts))
        await until(lambda: link.calls() == ["code.review"], "review")
        keyboard.type(b"Look at the tests too.\n")
        await until(lambda: len(link.calls()) == 2, "send")
        keyboard.close()
        assert await asyncio.wait_for(reviewing, WAIT_S) == 0

    try:
        with_link(short_tmp, link, scene)
    finally:
        keyboard.done()
    (asked,) = params_of(link, "code.review")
    assert {key: asked[key] for key in ("repo", "pull", "base")} == {
        "repo": "shop",
        "pull": 42,
        "base": "release",
    }
    # The review's session takes your later lines.
    (sent,) = params_of(link, "session.send")
    session = sent["session"]
    assert isinstance(session, str)
    assert screen.getvalue().startswith(f"Session {session}\n")
    assert errs.getvalue() == ""


def test_a_review_the_service_refuses_is_said_and_nothing_is_started(
    short_tmp: Path,
) -> None:
    unknown = refused_with("no_such_repo", "No repository named shop is set up.")
    link = ScriptedLink(answers={"code.review": unknown})
    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    code: list[int] = []

    async def scene(path: Path) -> None:
        parts = parts_on(path, keyboard, screen, errs)
        code.append(await start_review("shop", 42, None, parts))

    try:
        with_link(short_tmp, link, scene)
    finally:
        keyboard.done()
    assert code == [1]
    assert errs.getvalue() == "No repository named shop is set up.\n"
    assert screen.getvalue() == ""


def test_main_hands_the_repository_number_and_base_to_the_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = settings_for(tmp_path)
    put_in_use(settings)
    asked: list[tuple[str, int, str | None, Path]] = []

    async def reviewing(
        repo: str, pull: int, base: str | None, parts: CodeParts
    ) -> int:
        asked.append((repo, pull, base, parts.socket))
        return 0

    monkeypatch.setattr(main_module, "start_review", reviewing)
    argv = ["--config", str(settings), "review", "shop", "42"]
    assert main([*argv, "--base", "release"]) == 0
    assert main(argv) == 0
    socket = tmp_path / "store" / SOCKET_FILE
    assert asked == [("shop", 42, "release", socket), ("shop", 42, None, socket)]


@pytest.mark.parametrize("number", ["0", "042", "+42", "-4", " 42", "forty", "٤٢"])
def test_main_refuses_a_number_that_is_no_pull_request_s(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    number: str,
) -> None:
    settings = settings_for(tmp_path)
    put_in_use(settings)

    async def reviewing(
        repo: str, pull: int, base: str | None, parts: CodeParts
    ) -> int:
        raise AssertionError("no review is asked for")

    monkeypatch.setattr(main_module, "start_review", reviewing)
    with pytest.raises(SystemExit) as exited:
        main(["--config", str(settings), "review", "shop", number])
    assert exited.value.code == 2
    assert "is not a pull request's number" in capsys.readouterr().err


def test_the_review_command_is_checked_by_the_running_service(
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
        code = await asyncio.wait_for(start_review("shop", 42, None, parts), WAIT_S)
        stop_politely()
        assert await ended(running) == 0
        return code

    try:
        assert asyncio.run(play()) == 1
    finally:
        keyboard.done()
    # The repository has no GitHub name here, which the service says before
    # any session starts.
    assert errs.getvalue() == f"{NO_GITHUB_NAME.format(repo='shop')}\n"
    assert screen.getvalue() == ""
