"""The review command: a review of a pull request on a new session, through the service.

The link's tests play the chat with a plain connection, as the code
command's do. The command's tests run the whole service with coding on.
"""

import asyncio
import io
from pathlib import Path

import pytest

from lamplighter.adapters.socket_terminal import SOCKET_FILE
from lamplighter.app import main as main_module
from lamplighter.app.code_commands import NO_SERVICE, CodeParts, start_review
from lamplighter.app.link.code_starts import NO_GITHUB as NO_GITHUB_NAME
from lamplighter.app.main import main
from lamplighter.app.safe_mode import SAFE_NOTICE
from lamplighter.app.service import run_service
from lamplighter.app.terminal_link import NO_REPOSITORY, NOT_A_BRANCH, OTHER_VERSION
from lamplighter.ports import JsonValue, PullAsk, WorkspaceAsk, session_workspace_id
from lamplighter.ports.owner_link import refusal as refused_with
from tests.config_kit import put_in_use
from tests.service_kit import ended, served, stop_politely, until, wired_as_main
from tests.terminal_kit import Keyboard, Screen
from tests.test_code_command import WAIT_S, parts_on
from tests.test_coding_parts import coding_on
from tests.test_link_chat import ScriptedLink, params_of, with_link
from tests.test_socket_terminal import Served, connect, scene
from tests.test_store_commands import settings_for

type Frame = dict[str, JsonValue]


def review_ask(**changed: JsonValue) -> Frame:
    """Give a `review` frame for the made-up repository, with `changed` in it."""
    frame: Frame = {"v": 1, "type": "review", "repo": "shop", "pull": 42, "base": None}
    frame.update(changed)
    return frame


def test_a_review_ask_attaches_a_new_session_whose_first_line_the_service_puts(
    short_tmp: Path,
) -> None:
    served_link = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served_link)
        await chat.write(review_ask())
        answer = await chat.read()
        assert answer is not None and answer["type"] == "attached"
        assert answer["lines"] == []
        session = answer["session"]
        assert isinstance(session, str)
        # The line it put is saved, and its id said, as a typed one's is.
        # No prompt comes first: the line starts a run.
        acked = await chat.read()
        assert acked is not None and acked["type"] == "ack"
        await chat.write({"type": "line", "id": "line-1", "text": "Look at the tax."})
        assert await chat.read() == {"type": "ack", "id": "line-1"}
        first, second = await served_link.pending()
        assert first.native_id == acked["id"]
        assert (first.conversation, first.kind, first.private) == (
            session,
            "message",
            False,
        )
        assert first.text == "[Review pull request #42 of shop.]"
        # No request yet: the pull request's commits are known once fetched.
        assert first.workspace == WorkspaceAsk(
            session_workspace_id(session), None, PullAsk("shop", 42, "main")
        )
        assert (second.text, second.workspace) == ("Look at the tax.", None)

    scene(served_link, play())


def test_a_review_ask_with_a_base_is_made_against_that_branch(
    short_tmp: Path,
) -> None:
    served_link = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served_link)
        await chat.write(review_ask(base="release"))
        await chat.read()
        await chat.read()
        (first,) = await served_link.pending()
        assert first.workspace is not None
        assert first.workspace.review == PullAsk("shop", 42, "release")

    scene(served_link, play())


def test_a_review_of_a_repository_not_in_your_settings_is_refused(
    short_tmp: Path,
) -> None:
    served_link = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served_link)
        await chat.write(review_ask(repo="cafe", base="main"))
        refused = NO_REPOSITORY.format(repo="cafe")
        assert await chat.read() == {"type": "refused", "text": refused}
        assert await served_link.pending() == []

    scene(served_link, play())


@pytest.mark.parametrize("base", ["a:b", "-main", "two words", "HEAD", ""])
def test_a_review_against_a_name_git_refuses_as_a_branch_is_refused(
    short_tmp: Path, base: str
) -> None:
    served_link = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served_link)
        await chat.write(review_ask(base=base))
        refused = NOT_A_BRANCH.format(base=base)
        assert await chat.read() == {"type": "refused", "text": refused}
        assert await served_link.pending() == []

    scene(served_link, play())


@pytest.mark.parametrize(
    "ask",
    [
        review_ask(repo=None),
        review_ask(pull=0),
        review_ask(pull=-3),
        review_ask(pull=True),
        review_ask(pull="42"),
        review_ask(pull=4.2),
        review_ask(base=1),
        review_ask(made_up=1),
        {key: value for key, value in review_ask().items() if key != "base"},
    ],
)
def test_a_review_ask_that_does_not_read_is_closed_with_no_answer(
    short_tmp: Path, ask: Frame
) -> None:
    served_link = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served_link)
        await chat.write(ask)
        assert await chat.read() is None
        assert await served_link.pending() == []

    scene(served_link, play())


def test_a_review_ask_of_another_version_is_refused(short_tmp: Path) -> None:
    served_link = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served_link)
        # Another version's ask may carry other fields.
        await chat.write({"v": 2, "type": "review", "pull": "made-up"})
        assert await chat.read() == {"type": "refused", "text": OTHER_VERSION}

    scene(served_link, play())


def test_in_safe_mode_a_review_ask_is_refused(short_tmp: Path) -> None:
    served_link = Served(short_tmp, refusing=SAFE_NOTICE)

    async def play() -> None:
        chat = await connect(served_link)
        await chat.write(review_ask())
        assert await chat.read() == {"type": "refused", "text": SAFE_NOTICE}
        assert await served_link.pending() == []

    scene(served_link, play())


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
        wired_as_main(served(short_tmp, paired=False)), tmp_path / "copies"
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
