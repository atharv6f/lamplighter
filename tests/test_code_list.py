"""The list of workspaces: its text, its holders, `code list` and `/workspaces`.

The holders are asked of the service over its socket, played by the link
with stores in memory or by a small server that answers as the test says.
`/workspaces` runs through the whole service with coding on.
"""

import asyncio
import dataclasses
import io
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryWorkspace
from lamplighter.adapters.socket_terminal import SOCKET_FILE
from lamplighter.app import socket_client
from lamplighter.app.code_commands import NOT_TAKEN, list_workspaces, start_coding
from lamplighter.app.safe_mode import SAFE_NOTICE
from lamplighter.app.service import run_service
from lamplighter.app.socket_client import Refused, Unanswered, ask_holders
from lamplighter.app.terminal_link import HOLDERS_UNKNOWN, OTHER_VERSION
from lamplighter.core import NO_CODE_SETTINGS, SAFE_LINE, workspaces_text
from lamplighter.core import worker as worker_module
from lamplighter.core.recovery import unfinished_work
from lamplighter.core.workspace_list import HEADER, NO_WORKSPACES
from lamplighter.ports import (
    EffectLedger,
    EventLog,
    Failure,
    JsonValue,
    WorkspaceHandle,
    WorkspaceInfo,
    session_workspace_id,
)
from tests.service_kit import (
    ended,
    sent_starting,
    served,
    stop_politely,
    until,
    until_in_time,
)
from tests.terminal_kit import Keyboard, Screen
from tests.test_chat_attach import FRAME_BYTES, Played, with_server, write
from tests.test_code_command import parts_on
from tests.test_coding_parts import coding_on, runs_started
from tests.test_safe_mode import safe_start
from tests.test_socket_terminal import Served, connect, scene
from tests.workspace_kit import CODE_RULES, REPOS, code_request

ONE = "w" + "1" * 16
TWO = "w" + "2" * 16
GONE = "w" + "3" * 16
BASE = "a" * 40
TIP = "b" * 40
AT = "2026-11-26T07:30:00.000Z"
type Frame = dict[str, JsonValue]
type Answer = Callable[[asyncio.StreamReader, asyncio.StreamWriter], Awaitable[None]]


def info(workspace_id: str, **changed: object) -> WorkspaceInfo:
    """A ready workspace of the made-up repository, with `changed` in it."""
    made = WorkspaceInfo(
        workspace_id=workspace_id,
        repo="shop",
        state="ready",
        base=BASE,
        branch_tip=TIP,
        created_at=AT,
        tainted=False,
        private=False,
        job=None,
        request=code_request(),
    )
    return dataclasses.replace(made, **changed)  # pyright: ignore[reportArgumentType]


def test_the_list_shows_each_workspace_and_the_session_holding_it() -> None:
    infos = (
        info(ONE),
        info(TWO, state="discarded", branch_tip=None, tainted=True),
        WorkspaceInfo(
            GONE, "", "unfinished", None, None, None, False, False, None, None
        ),
    )
    assert workspaces_text(infos, {ONE: "sess-coding"}).splitlines() == [
        HEADER,
        f"{ONE}  shop  ready  aaaaaaaaaaaa  bbbbbbbbbbbb  {AT}  no  no  sess-coding",
        f"{TWO}  shop  discarded  aaaaaaaaaaaa  -  {AT}  yes  no  -",
        f"{GONE}  -  unfinished  -  -  -  no  no  -",
    ]
    assert workspaces_text((), {}) == NO_WORKSPACES


def test_the_service_answers_which_session_holds_each_copy(short_tmp: Path) -> None:
    served_link = Served(short_tmp)
    served_link.holders = {ONE: "sess-coding"}

    async def play() -> None:
        chat = await connect(served_link)
        await chat.write({"v": 1, "type": "holders"})
        assert await chat.read() == {
            "type": "holders",
            "holders": {ONE: "sess-coding"},
        }
        assert await chat.read() is None

    scene(served_link, play())


def test_holders_not_yet_known_are_refused(short_tmp: Path) -> None:
    served_link = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served_link)
        await chat.write({"v": 1, "type": "holders"})
        assert await chat.read() == {"type": "refused", "text": HOLDERS_UNKNOWN}

    scene(served_link, play())


@pytest.mark.parametrize(
    ("refusing", "ask", "answer"),
    [
        (SAFE_NOTICE, {"v": 1, "type": "holders"}, SAFE_NOTICE),
        (None, {"v": 2, "type": "holders"}, OTHER_VERSION),
    ],
)
def test_a_holders_ask_in_safe_mode_or_of_another_version_is_refused(
    short_tmp: Path, refusing: str | None, ask: dict[str, object], answer: str
) -> None:
    served_link = Served(short_tmp, refusing=refusing)
    served_link.holders = {ONE: "sess-coding"}

    async def play() -> None:
        chat = await connect(served_link)
        await chat.write(ask)  # pyright: ignore[reportArgumentType]
        assert await chat.read() == {"type": "refused", "text": answer}

    scene(served_link, play())


def test_a_holders_ask_that_does_not_read_is_closed_with_no_answer(
    short_tmp: Path,
) -> None:
    served_link = Served(short_tmp)
    served_link.holders = {ONE: "sess-coding"}

    async def play() -> None:
        chat = await connect(served_link)
        await chat.write({"v": 1, "type": "holders", "made_up": 1})
        assert await chat.read() is None

    scene(served_link, play())


def test_the_client_tells_each_way_the_holders_ask_can_end(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def silent(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        await played.read(reader)
        await asyncio.sleep(1.0)

    def answering(frame: Frame) -> Answer:
        async def reply(
            reader: asyncio.StreamReader, writer: asyncio.StreamWriter
        ) -> None:
            await played.read(reader)
            write(writer, frame)

        return reply

    def asked() -> object:
        return asyncio.run(with_server(played, ask_holders(played.path, FRAME_BYTES)))

    path = short_tmp / SOCKET_FILE
    monkeypatch.setattr(socket_client, "STATUS_S", 0.05)
    played = Played(path, answering({"type": "holders", "holders": {ONE: "s"}}))
    assert asked() == {ONE: "s"}
    assert played.frames == [{"v": 1, "type": "holders"}]
    played = Played(path, answering({"type": "refused", "text": "Made up."}))
    assert asked() == Refused("Made up.")
    unreadable: list[Frame] = [
        {"type": "holders", "holders": {ONE: 7}},
        {"type": "holders", "holders": [ONE]},
        {"type": "made-up"},
    ]
    for frame in unreadable:
        played = Played(path, answering(frame))
        assert asked() == Unanswered()
    played = Played(path, silent)
    assert asked() == Unanswered()
    assert asyncio.run(ask_holders(short_tmp / "none.sock", FRAME_BYTES)) is None


def made_copy(folder: Path) -> InMemoryWorkspace:
    """A workspace with one copy of the made-up repository, made as ONE."""
    workspace = InMemoryWorkspace(folder, REPOS, {"shop": CODE_RULES})

    async def make() -> None:
        made = await workspace.create(ONE, code_request(), AT)
        assert isinstance(made, WorkspaceHandle), made

    asyncio.run(make())
    return workspace


def listed(
    path: Path, workspace: InMemoryWorkspace, served_link: Served | None
) -> tuple[int, str, str]:
    """Run `code list` against the link, or with no service, and give what it said."""
    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    parts = parts_on(path, keyboard, screen, errs)
    codes: list[int] = []

    async def play() -> None:
        codes.append(await list_workspaces(workspace, parts))

    try:
        if served_link is None:
            asyncio.run(play())
        else:
            scene(served_link, play())
    finally:
        keyboard.done()
    return codes[0], screen.getvalue(), errs.getvalue()


def test_code_list_shows_the_holders_the_service_gives(
    short_tmp: Path, tmp_path: Path
) -> None:
    workspace = made_copy(tmp_path / "copies")
    served_link = Served(short_tmp)
    served_link.holders = {ONE: "sess-coding"}
    code, out, err = listed(served_link.path, workspace, served_link)
    assert (code, err) == (0, "")
    [header, line] = out.splitlines()
    assert header == HEADER
    assert line.startswith(f"{ONE}  shop  ready  ")
    assert line.endswith(f"  {AT}  no  no  sess-coding")


def test_code_list_with_no_service_shows_no_holder(
    short_tmp: Path, tmp_path: Path
) -> None:
    workspace = made_copy(tmp_path / "copies")
    code, out, err = listed(short_tmp / SOCKET_FILE, workspace, None)
    assert (code, err) == (0, "")
    assert out.splitlines()[1].endswith(f"  {AT}  no  no  -")


def test_code_list_lists_nothing_when_the_holders_are_not_known(
    short_tmp: Path, tmp_path: Path
) -> None:
    workspace = made_copy(tmp_path / "copies")
    code, out, err = listed(short_tmp / SOCKET_FILE, workspace, Served(short_tmp))
    assert (code, out, err) == (1, "", f"{HOLDERS_UNKNOWN}\n")

    async def closes(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        await played.read(reader)

    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    played = Played(short_tmp / SOCKET_FILE, closes)
    parts = parts_on(played.path, keyboard, screen, errs)
    try:
        asking = list_workspaces(workspace, parts)
        assert asyncio.run(with_server(played, asking)) == 1
    finally:
        keyboard.done()
    assert (screen.getvalue(), errs.getvalue()) == ("", f"{NOT_TAKEN}\n")


class UnreadableWorkspace(InMemoryWorkspace):
    """A workspace whose list cannot be read."""

    async def workspaces(self) -> tuple[WorkspaceInfo, ...] | Failure:
        return Failure(
            kind="unavailable", effect="none", message="Made up.", source="test"
        )


def test_code_list_says_why_the_workspaces_could_not_be_listed(
    short_tmp: Path, tmp_path: Path
) -> None:
    workspace = UnreadableWorkspace(tmp_path, REPOS, {"shop": CODE_RULES})
    code, out, err = listed(short_tmp / SOCKET_FILE, workspace, None)
    assert (code, out) == (1, "")
    assert err == "The workspaces could not be listed: Made up.\n"


def test_workspaces_on_telegram_names_the_session_whose_run_holds_the_copy(
    short_tmp: Path, tmp_path: Path
) -> None:
    made = coding_on(served(short_tmp, held=True), tmp_path / "copies").served
    shown: list[str] = []

    async def scene_() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("/code shop Add a discount.")
        await until(lambda: made.model.begun == 1, "call the model")
        made.api.message("/workspaces")
        await until(lambda: bool(sent_starting(made.api, HEADER)), "list")
        shown.extend(sent_starting(made.api, HEADER))
        made.model.release()
        await until_in_time(
            lambda: bool(sent_starting(made.api, "Answer 1.")), made.clock, "answer"
        )
        made.api.message("/workspaces")
        await until_in_time(
            lambda: len(sent_starting(made.api, HEADER)) == 2, made.clock, "list"
        )
        shown.append(sent_starting(made.api, HEADER)[1])
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene_()) == 0
    (started,) = runs_started(made.folder)
    session = started.session_id
    copy = session_workspace_id(session)
    held, freed = (text.splitlines() for text in shown)
    assert held[0] == freed[0] == HEADER
    assert held[1].startswith(f"{copy}  shop  ready  ")
    # While its run is open the copy is the session's, and once it ends,
    # no one's.
    assert held[1].endswith(f"  no  no  {session}")
    assert freed[1].endswith("  no  no  -")


def test_workspaces_with_no_code_settings_says_so(short_tmp: Path) -> None:
    made = served(short_tmp)

    async def scene_() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("/workspaces")
        await until(lambda: bool(sent_starting(made.api, NO_CODE_SETTINGS)), "answer")
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene_()) == 0
    assert sent_starting(made.api, NO_CODE_SETTINGS) == [NO_CODE_SETTINGS]


def test_workspaces_in_safe_mode_says_why_it_lists_none_and_nothing_else(
    short_tmp: Path, tmp_path: Path
) -> None:
    made = coding_on(safe_start(short_tmp), tmp_path / "copies").served

    async def scene_() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: SAFE_NOTICE in made.api.sent_texts(), "say safe mode")
        made.api.message("/workspaces")
        # Messages are taken in order, so once the status is answered any
        # notice for the command before it has been sent too.
        made.api.message("/status")
        await until_in_time(
            lambda: bool(sent_starting(made.api, SAFE_LINE)), made.clock, "answer"
        )
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene_()) == 0
    # The notice only once, at the start: the command got its own answer.
    assert made.api.sent_texts()[:2] == [SAFE_NOTICE, HOLDERS_UNKNOWN]
    assert made.api.sent_texts().count(SAFE_NOTICE) == 1


def test_the_holders_are_refused_until_the_open_runs_are_noted(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = served(short_tmp, paired=False)
    noting = asyncio.Event()

    async def held_back(log: EventLog, ledger: EffectLedger) -> object:
        # The start reads the work a kill left only once the test says.
        await noting.wait()
        return await unfinished_work(log, ledger)

    monkeypatch.setattr(worker_module, "unfinished_work", held_back)
    path = made.folder / SOCKET_FILE

    async def scene_() -> tuple[object, object]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(path.exists, "open its socket")
        early = await ask_holders(path, FRAME_BYTES)
        noting.set()
        later: object = None
        for _ in range(100):
            later = await ask_holders(path, FRAME_BYTES)
            if not isinstance(later, Refused):
                break
            await asyncio.sleep(0.01)
        stop_politely()
        assert await ended(running) == 0
        return early, later

    early, later = asyncio.run(scene_())
    assert early == Refused(HOLDERS_UNKNOWN)
    assert later == {}


def test_a_run_a_kill_left_open_is_named_once_the_start_has_noted_it(
    short_tmp: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = coding_on(
        served(short_tmp, paired=False, held=True), tmp_path / "copies"
    ).served
    noting = asyncio.Event()

    async def held_back(log: EventLog, ledger: EffectLedger) -> object:
        await noting.wait()
        return await unfinished_work(log, ledger)

    path = made.folder / SOCKET_FILE

    async def killed() -> None:
        # A run in its copy, cut off while it waits for the model.
        keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
        parts = parts_on(path, keyboard, screen, errs)
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(path.exists, "open its socket")
        coding = asyncio.ensure_future(start_coding("shop", None, False, parts))
        try:
            await until(lambda: screen.getvalue().endswith("> "), "show the prompt")
            keyboard.type(b"Add a discount.\n")
            await until(lambda: made.model.begun == 1, "call the model")
            running.cancel()
            coding.cancel()
            await asyncio.wait([running, coding])
        finally:
            keyboard.done()

    async def started_again() -> tuple[object, object]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(path.exists, "open its socket")
        early = await ask_holders(path, FRAME_BYTES)
        noting.set()
        later: object = None
        for _ in range(100):
            later = await ask_holders(path, FRAME_BYTES)
            if not isinstance(later, Refused):
                break
            await asyncio.sleep(0.01)
        stop_politely()
        assert await ended(running) == 0
        return early, later

    asyncio.run(killed())
    made.model.hold_again()
    monkeypatch.setattr(worker_module, "unfinished_work", held_back)
    early, later = asyncio.run(started_again())
    (started,) = runs_started(made.folder)
    # Before the start has read the run the kill left open, it would be
    # missed, so the ask is refused; once read, the run holds its copy.
    assert early == Refused(HOLDERS_UNKNOWN)
    assert later == {session_workspace_id(started.session_id): started.session_id}
