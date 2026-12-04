"""`lamplighter code discard`: your typed yes, then the service discards the copy.

The command's side runs against the link or a small server that answers
as the test says. The service's side runs with made-up workers, and then
through the whole service with coding on.
"""

import asyncio
import dataclasses
import io
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import cast

import pytest

from lamplighter.adapters.in_memory import InMemoryWorkspace
from lamplighter.adapters.socket_terminal import (
    SOCKET_FILE,
    DiscardAsk,
    TerminalConnection,
)
from lamplighter.app import main as main_module
from lamplighter.app.code_commands import (
    ALREADY_DISCARDED,
    DISCARD_GOES,
    DISCARD_QUESTION,
    DISCARD_UNANSWERED,
    DISCARD_WAITS,
    NO_DISCARD_SERVICE,
    NOT_TAKEN,
    NOTHING_DISCARDED,
    discard_workspace,
)
from lamplighter.app.coding_parts import CodingBuild
from lamplighter.app.config import Config
from lamplighter.app.main import main
from lamplighter.app.safe_mode import SAFE_NOTICE
from lamplighter.app.service import run_service
from lamplighter.app.service_discard import (
    BAD_ID,
    DISCARDED,
    HELD,
    RUNS_NOT_READ,
    SAVED_SINCE,
    answer_discard,
)
from lamplighter.app.socket_client import Refused, Unanswered, ask_discard, ask_holders
from lamplighter.app.terminal_link import HOLDERS_UNKNOWN, OTHER_VERSION
from lamplighter.app.worker_lanes import WorkerLanes
from lamplighter.core import NO_CODE_SETTINGS, NoCoding, Worker
from lamplighter.core import worker as worker_module
from lamplighter.core.recovery import unfinished_work
from lamplighter.ports import (
    EffectLedger,
    EventLog,
    Failure,
    JsonValue,
    Snapshot,
    WorkspaceHandle,
    WorkspaceInfo,
    session_workspace_id,
)
from tests.config_kit import put_in_use
from tests.service_kit import Served as ServedService
from tests.service_kit import ended, served, stop_politely, until, until_in_time
from tests.terminal_kit import Keyboard, Screen
from tests.test_chat_attach import FRAME_BYTES, Played, with_server, write
from tests.test_code_command import parts_on
from tests.test_code_diff import SavedWorkspace
from tests.test_coding_build import coded
from tests.test_coding_parts import coding_on
from tests.test_socket_terminal import Served, connect, scene
from tests.test_store_commands import settings_for
from tests.workspace_kit import CODE_RULES, REPOS, code_request

ONE = "w" + "1" * 16
TWO = "w" + "2" * 16
AT = "2026-11-26T07:30:00.000Z"
type Frame = dict[str, JsonValue]
UNANSWERED = DISCARD_UNANSWERED.format(workspace_id=ONE)
DISCARD_FRAME: Frame = {
    "v": 1,
    "type": "discard",
    "workspace": ONE,
    "commit": "c" * 40,
    "problem": None,
}
type Answer = Callable[[asyncio.StreamReader, asyncio.StreamWriter], Awaitable[None]]


def made_copy(folder: Path) -> InMemoryWorkspace:
    """A workspace with one copy of the made-up repository, made as ONE."""
    workspace = InMemoryWorkspace(folder, REPOS, {"shop": CODE_RULES})
    made = asyncio.run(workspace.create(ONE, code_request(), AT))
    assert isinstance(made, WorkspaceHandle), made
    return workspace


@dataclasses.dataclass
class Typed:
    """What you type at each question, and the questions asked."""

    line: str | None
    asked: list[str] = dataclasses.field(default_factory=lambda: list[str]())

    def __call__(self, question: str) -> str | None:
        self.asked.append(question)
        return self.line


def discarded(
    path: Path,
    workspace: InMemoryWorkspace,
    typed: Typed,
    serve: Callable[[Awaitable[int]], int],
    workspace_id: str = ONE,
) -> tuple[int, str, str]:
    """Run `code discard` with `serve` playing the service, and give what it said."""
    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    parts = dataclasses.replace(parts_on(path, keyboard, screen, errs), ask=typed)
    try:
        code = serve(discard_workspace(workspace, workspace_id, parts))
    finally:
        keyboard.done()
    return code, screen.getvalue(), errs.getvalue()


def on_link(served_link: Served) -> Callable[[Awaitable[int]], int]:
    """Serve the command with the link, and give its exit code."""

    def serve(command: Awaitable[int]) -> int:
        codes: list[int] = []

        async def play() -> None:
            codes.append(await command)

        scene(served_link, play())
        return codes[0]

    return serve


def on_server(played: Played) -> Callable[[Awaitable[int]], int]:
    """Serve the command with a small server that answers as the test says."""
    return lambda command: asyncio.run(with_server(played, command))


def no_service(command: Awaitable[int]) -> int:
    """Run the command with nothing at the socket."""

    async def run() -> int:
        return await command

    return asyncio.run(run())


def test_the_copy_is_discarded_once_you_type_its_id_again(
    short_tmp: Path, tmp_path: Path
) -> None:
    workspace = made_copy(tmp_path)
    handle = asyncio.run(workspace.create(ONE, code_request(), AT))
    assert isinstance(handle, WorkspaceHandle)
    (Path(handle.folder) / "notes.txt").write_text("one\ntwo\n")
    (Path(handle.folder) / "todo.txt").write_text("")
    saved = asyncio.run(workspace.diff(ONE, AT))
    assert isinstance(saved, Snapshot) and saved.commit is not None
    served_link = Served(short_tmp)
    served_link.holders = {}
    typed = Typed(ONE)
    code, out, err = discarded(served_link.path, workspace, typed, on_link(served_link))
    assert (code, err) == (0, "")
    assert out == (
        f"The newest save of workspace {ONE} changes 2 files:"
        " 2 lines added and 0 removed.\n"
        f"{DISCARD_GOES}\n{DISCARD_WAITS}\nMade-up discard of {ONE}.\n"
    )
    assert typed.asked == [DISCARD_QUESTION]
    # The yes is for the save you were shown.
    assert served_link.discard_asks == [DiscardAsk(1, ONE, saved.commit, None)]


def test_one_file_and_one_line_are_said_as_one(short_tmp: Path, tmp_path: Path) -> None:
    workspace = made_copy(tmp_path)
    handle = asyncio.run(workspace.create(ONE, code_request(), AT))
    assert isinstance(handle, WorkspaceHandle)
    (Path(handle.folder) / "notes.txt").write_text("one\n")
    assert not isinstance(asyncio.run(workspace.diff(ONE, AT)), Failure)
    served_link = Served(short_tmp)
    served_link.holders = {}
    _, out, _ = discarded(
        served_link.path, workspace, Typed(None), on_link(served_link)
    )
    assert out.splitlines()[0] == (
        f"The newest save of workspace {ONE} changes 1 file:"
        " 1 line added and 0 removed."
    )


def test_a_copy_already_discarded_is_said_to_be(
    short_tmp: Path, tmp_path: Path
) -> None:
    workspace = made_copy(tmp_path)
    assert asyncio.run(workspace.discard(ONE)) is None
    served_link = Served(short_tmp)
    served_link.holders = {}
    code, out, err = discarded(
        served_link.path, workspace, Typed(ONE), on_link(served_link)
    )
    assert (code, err) == (0, "")
    assert out == (
        f"{ALREADY_DISCARDED.format(workspace_id=ONE)}\n{DISCARD_WAITS}\n"
        f"Made-up discard of {ONE}.\n"
    )


def test_anything_but_the_id_typed_again_discards_nothing(
    short_tmp: Path, tmp_path: Path
) -> None:
    workspace = made_copy(tmp_path)
    for line in (None, "yes", ONE.upper(), f" {ONE}"):
        served_link = Served(short_tmp)
        served_link.holders = {}
        code, out, err = discarded(
            served_link.path, workspace, Typed(line), on_link(served_link)
        )
        assert (code, err) == (0, "")
        assert out == (
            f"Workspace {ONE} has no save yet.\n{DISCARD_GOES}\n{NOTHING_DISCARDED}\n"
        )
        assert served_link.discard_asks == []


def test_a_copy_an_open_run_holds_is_refused_before_you_are_asked(
    short_tmp: Path, tmp_path: Path
) -> None:
    workspace = made_copy(tmp_path)
    served_link = Served(short_tmp)
    served_link.holders = {ONE: "sess-coding"}
    typed = Typed(ONE)
    code, out, err = discarded(served_link.path, workspace, typed, on_link(served_link))
    assert (code, out) == (1, "")
    assert err == HELD.format(workspace_id=ONE, session_id="sess-coding") + "\n"
    assert typed.asked == []
    assert served_link.discard_asks == []


def test_with_no_service_or_holders_not_known_nothing_is_asked(
    short_tmp: Path, tmp_path: Path
) -> None:
    workspace = made_copy(tmp_path)
    typed = Typed(ONE)
    path = short_tmp / SOCKET_FILE
    assert discarded(path, workspace, typed, no_service) == (
        1,
        "",
        f"{NO_DISCARD_SERVICE}\n",
    )
    served_link = Served(short_tmp)
    code, out, err = discarded(path, workspace, typed, on_link(served_link))
    assert (code, out, err) == (1, "", f"{HOLDERS_UNKNOWN}\n")
    assert typed.asked == []


def test_a_save_that_did_not_go_through_is_said_before_the_question(
    short_tmp: Path, tmp_path: Path
) -> None:
    refused = Snapshot(
        commit=None,
        tree=None,
        files=(),
        added=0,
        removed=0,
        diff_text="",
        diff_cut=False,
        problem="Made up.",
        not_plain_python=(),
    )
    workspace = SavedWorkspace(tmp_path, refused)
    served_link = Served(short_tmp)
    served_link.holders = {}
    code, out, err = discarded(
        served_link.path, workspace, Typed(ONE), on_link(served_link)
    )
    assert (code, err) == (0, "")
    assert out.splitlines()[0] == (
        f"The newest save of workspace {ONE} did not go through."
    )
    assert served_link.discard_asks == [DiscardAsk(1, ONE, None, "Made up.")]


def test_an_id_that_breaks_the_rule_or_names_no_copy_is_refused(
    short_tmp: Path, tmp_path: Path
) -> None:
    workspace = made_copy(tmp_path)
    typed = Typed(TWO)
    path = short_tmp / SOCKET_FILE
    said = "The workspace id '../records/x' breaks the id rule.\n"
    assert discarded(path, workspace, typed, no_service, "../records/x") == (
        1,
        "",
        said,
    )
    served_link = Served(short_tmp)
    served_link.holders = {}
    code, out, err = discarded(
        path, workspace, typed, on_link(served_link), workspace_id=TWO
    )
    assert (code, out) == (1, "")
    assert err == f"Workspace {TWO} was not made by the harness.\n"
    assert typed.asked == []


def answering(played: list[Played], discard: Frame | None) -> Answer:
    """Answer the holders ask with none, and the discard ask with `discard`.

    With `discard` None the server closes with no answer.
    """

    async def reply(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        frame = await played[0].read(reader)
        if frame is not None and frame.get("type") == "holders":
            write(writer, {"type": "holders", "holders": {}})
        elif discard is not None:
            write(writer, discard)

    return reply


def test_the_command_says_each_way_the_discard_ask_can_end(
    short_tmp: Path, tmp_path: Path
) -> None:
    workspace = made_copy(tmp_path)
    path = short_tmp / SOCKET_FILE
    cases: list[tuple[Frame | None, int, str, str]] = [
        ({"type": "refused", "text": "Made up."}, 1, "", "Made up.\n"),
        ({"type": "made-up"}, 1, "", f"{UNANSWERED}\n"),
        (None, 1, "", f"{UNANSWERED}\n"),
    ]
    for frame, code, said, errors in cases:
        played: list[Played] = []
        played.append(Played(path, answering(played, frame)))
        out = discarded(path, workspace, Typed(ONE), on_server(played[0]))
        assert out[0] == code
        assert out[1].endswith(f"{DISCARD_GOES}\n{DISCARD_WAITS}\n{said}")
        assert out[2] == errors
        assert played[0].frames == [
            {"v": 1, "type": "holders"},
            {
                "v": 1,
                "type": "discard",
                "workspace": ONE,
                "commit": None,
                "problem": None,
            },
        ]


def test_the_holders_ask_left_unanswered_is_said(
    short_tmp: Path, tmp_path: Path
) -> None:
    workspace = made_copy(tmp_path)

    async def closes(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        await played.read(reader)

    played = Played(short_tmp / SOCKET_FILE, closes)
    code, out, err = discarded(played.path, workspace, Typed(ONE), on_server(played))
    assert (code, out, err) == (1, "", f"{NOT_TAKEN}\n")


def test_the_client_tells_each_way_the_discard_ask_can_end(short_tmp: Path) -> None:
    path = short_tmp / SOCKET_FILE

    def asked(frame: Frame | None) -> object:
        played: list[Played] = []
        played.append(Played(path, answering(played, frame)))
        asking = ask_discard(path, ONE, None, "Made up.", FRAME_BYTES)
        return asyncio.run(with_server(played[0], asking))

    assert asked({"type": "discarded", "text": "Gone."}) == "Gone."
    assert asked({"type": "refused", "text": "Made up."}) == Refused("Made up.")
    assert asked({"type": "made-up"}) == Unanswered()
    assert asked(None) == Unanswered()
    nowhere = short_tmp / "none.sock"
    assert asyncio.run(ask_discard(nowhere, ONE, None, None, FRAME_BYTES)) is None


def test_the_link_hands_a_discard_ask_on_and_refuses_one_that_does_not_fit(
    short_tmp: Path,
) -> None:
    served_link = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served_link)
        await chat.write(DISCARD_FRAME)
        assert await chat.read() == {
            "type": "discarded",
            "text": f"Made-up discard of {ONE}.",
        }
        assert await chat.read() is None
        for unreadable in (
            {**DISCARD_FRAME, "workspace": 7},
            {"v": 1, "type": "discard"},
            {**DISCARD_FRAME, "made_up": 1},
            {**DISCARD_FRAME, "commit": 7},
            {**DISCARD_FRAME, "problem": 7},
            {"v": 1, "type": "discard", "workspace": ONE},
        ):
            chat = await connect(served_link)
            await chat.write(unreadable)  # pyright: ignore[reportArgumentType]
            assert await chat.read() is None
        chat = await connect(served_link)
        await chat.write({"v": 2, "type": "discard", "workspace": ONE, "more": 1})
        assert await chat.read() == {"type": "refused", "text": OTHER_VERSION}

    scene(served_link, play())
    assert served_link.discard_asks == [DiscardAsk(1, ONE, "c" * 40, None)]


def test_a_discard_ask_in_safe_mode_is_refused(short_tmp: Path) -> None:
    served_link = Served(short_tmp, refusing=SAFE_NOTICE)

    async def play() -> None:
        chat = await connect(served_link)
        await chat.write(DISCARD_FRAME)
        assert await chat.read() == {"type": "refused", "text": SAFE_NOTICE}

    scene(served_link, play())
    assert served_link.discard_asks == []


class Connection:
    """The chat's end of a discard ask, as the service answers it."""

    def __init__(self) -> None:
        self.said: list[tuple[str, str]] = []

    async def refuse(self, text: str) -> None:
        self.said.append(("refused", text))

    async def answer_discard(self, text: str) -> None:
        self.said.append(("discarded", text))


class CodeWorker:
    """The coding lane's worker, with the holders a test gives."""

    def __init__(self, holders: dict[str, str]) -> None:
        self.held = holders
        self.between = 0

    def holders(self) -> dict[str, str]:
        return dict(self.held)

    async def between_turns[T](self, work: Callable[[], Awaitable[T]]) -> T:
        self.between += 1
        return await work()


def answered(
    workspace: InMemoryWorkspace,
    workspace_id: str,
    holders: dict[str, str],
    seen: tuple[str | None, str | None] = (None, None),
) -> tuple[list[tuple[str, str]], int]:
    """Answer a discard ask with made-up workers, and give what the chat was told.

    `seen` is the newest save the ask says you were shown: none by default.
    """
    connection, code = Connection(), CodeWorker(holders)
    workers = WorkerLanes(cast(Worker, None), cast(Worker, code))
    asyncio.run(
        answer_discard(
            cast(TerminalConnection, connection),
            DiscardAsk(1, workspace_id, *seen),
            workers,
            workspace,
        )
    )
    return connection.said, code.between


def state_of(workspace: InMemoryWorkspace, workspace_id: str) -> str:
    """The state the workspace's list gives the copy."""
    infos = asyncio.run(workspace.workspaces())
    assert not isinstance(infos, Failure)
    return {info.workspace_id: info.state for info in infos}[workspace_id]


def test_the_service_discards_a_copy_no_run_holds_in_the_coding_lane(
    tmp_path: Path,
) -> None:
    workspace = made_copy(tmp_path)
    said = [("discarded", DISCARDED.format(workspace_id=ONE))]
    assert answered(workspace, ONE, {TWO: "sess-other"}) == (said, 1)
    assert state_of(workspace, ONE) == "discarded"
    # A second discard is the same as one.
    assert answered(workspace, ONE, {}) == (said, 1)


def test_the_service_checks_again_that_no_run_holds_the_copy(tmp_path: Path) -> None:
    workspace = made_copy(tmp_path)
    held = HELD.format(workspace_id=ONE, session_id="sess-coding")
    assert answered(workspace, ONE, {ONE: "sess-coding"}) == ([("refused", held)], 1)
    assert state_of(workspace, ONE) == "ready"


def test_the_service_refuses_a_copy_saved_since_you_were_shown_it(
    tmp_path: Path,
) -> None:
    workspace = made_copy(tmp_path)
    saved = asyncio.run(workspace.diff(ONE, AT))
    assert isinstance(saved, Snapshot)
    since = SAVED_SINCE.format(workspace_id=ONE)
    assert answered(workspace, ONE, {}) == ([("refused", since)], 1)
    assert answered(workspace, ONE, {}, (saved.commit, "Made up.")) == (
        [("refused", since)],
        1,
    )
    assert state_of(workspace, ONE) == "ready"
    said = [("discarded", DISCARDED.format(workspace_id=ONE))]
    assert answered(workspace, ONE, {}, (saved.commit, None)) == (said, 1)


class ForgottenSaves(InMemoryWorkspace):
    """A workspace whose saves git no longer has, as after a discard's clean-up."""

    async def newest(self, workspace_id: str) -> Snapshot | None | Failure:
        return Failure(
            kind="unavailable", effect="none", message="Made-up bad object.", source="t"
        )


def test_a_copy_discarded_is_discarded_again_with_no_save_read(
    short_tmp: Path, tmp_path: Path
) -> None:
    workspace = ForgottenSaves(tmp_path, REPOS, {"shop": CODE_RULES})
    assert isinstance(
        asyncio.run(workspace.create(ONE, code_request(), AT)), WorkspaceHandle
    )
    # While the copy is ready its save is needed, and the failure is said.
    said = [("refused", "Made-up bad object.")]
    assert answered(workspace, ONE, {}) == (said, 1)
    assert asyncio.run(workspace.discard(ONE)) is None
    done = [("discarded", DISCARDED.format(workspace_id=ONE))]
    assert answered(workspace, ONE, {}) == (done, 1)
    served_link = Served(short_tmp)
    served_link.holders = {}
    code, out, err = discarded(
        served_link.path, workspace, Typed(ONE), on_link(served_link)
    )
    assert (code, err) == (0, "")
    assert out.startswith(ALREADY_DISCARDED.format(workspace_id=ONE))
    assert served_link.discard_asks == [DiscardAsk(1, ONE, None, None)]


def test_only_the_copy_named_being_discarded_skips_the_save_check(
    tmp_path: Path,
) -> None:
    workspace = made_copy(tmp_path)
    assert asyncio.run(workspace.discard(ONE)) is None
    assert isinstance(
        asyncio.run(workspace.create(TWO, code_request(), AT)), WorkspaceHandle
    )
    assert not isinstance(asyncio.run(workspace.diff(TWO, AT)), Failure)
    since = SAVED_SINCE.format(workspace_id=TWO)
    assert answered(workspace, TWO, {}) == ([("refused", since)], 1)


class UnlistedWorkspace(InMemoryWorkspace):
    """A workspace whose list cannot be read."""

    async def workspaces(self) -> tuple[WorkspaceInfo, ...] | Failure:
        return Failure(
            kind="unavailable", effect="none", message="Made-up list.", source="t"
        )


def test_the_service_says_why_the_copy_s_state_could_not_be_read(
    tmp_path: Path,
) -> None:
    workspace = UnlistedWorkspace(tmp_path, REPOS, {"shop": CODE_RULES})
    assert isinstance(
        asyncio.run(workspace.create(ONE, code_request(), AT)), WorkspaceHandle
    )
    assert answered(workspace, ONE, {}) == ([("refused", "Made-up list.")], 1)


class UndiscardableWorkspace(InMemoryWorkspace):
    """A workspace whose discard fails."""

    async def discard(self, workspace_id: str) -> None | Failure:
        return Failure(
            kind="unavailable", effect="none", message="Made-up fault.", source="t"
        )


def test_the_service_says_why_a_discard_did_not_go_through(tmp_path: Path) -> None:
    workspace = UndiscardableWorkspace(tmp_path, REPOS, {"shop": CODE_RULES})
    assert isinstance(
        asyncio.run(workspace.create(ONE, code_request(), AT)), WorkspaceHandle
    )
    assert answered(workspace, ONE, {}) == ([("refused", "Made-up fault.")], 1)


def test_the_service_refuses_a_bad_id_and_says_why_a_discard_failed(
    tmp_path: Path,
) -> None:
    workspace = made_copy(tmp_path)
    bad = BAD_ID.format(workspace_id="../x")
    assert answered(workspace, "../x", {}) == ([("refused", bad)], 0)
    unknown = f"Workspace {TWO} was not made by the harness."
    assert answered(workspace, TWO, {}) == ([("refused", unknown)], 1)


def test_the_running_service_discards_a_copy_once_its_run_has_ended(
    short_tmp: Path, tmp_path: Path
) -> None:
    coding = coding_on(served(short_tmp, held=True), tmp_path / "copies")
    made = coding.served
    workspace = workspace_of(made.parts.coding)
    path = made.folder / SOCKET_FILE

    async def scene_() -> tuple[str, str, bool, object, object]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("/code shop Add a discount.")
        await until(lambda: made.model.begun == 1, "call the model")
        holders = await holders_given(path)
        (copy,) = holders
        # The turn is going on, so the discard waits for it to end. The
        # run saves the copy as it ends, so a yes given before is refused.
        early = asyncio.ensure_future(ask_discard(path, copy, None, None, FRAME_BYTES))
        await asyncio.sleep(0.05)
        waited = not early.done()
        made.model.release()
        await until_in_time(early.done, made.clock, "answer the discard")
        newest = await workspace.newest(copy)
        assert isinstance(newest, Snapshot)
        later = await ask_discard(path, copy, newest.commit, None, FRAME_BYTES)
        stop_politely()
        assert await ended(running) == 0
        return copy, holders[copy], waited, early.result(), later

    copy, holder, waited, early, later = asyncio.run(scene_())
    assert copy == session_workspace_id(holder)
    assert waited
    assert early == Refused(SAVED_SINCE.format(workspace_id=copy))
    assert later == DISCARDED.format(workspace_id=copy)
    assert state_of(workspace, copy) == "discarded"


def workspace_of(coding: CodingBuild | NoCoding) -> InMemoryWorkspace:
    """The copies the service's coding works in, as the test made them."""
    assert isinstance(coding, CodingBuild)
    assert isinstance(coding.workspace, InMemoryWorkspace)
    return coding.workspace


def test_a_stop_ends_a_discard_waiting_for_a_turn_with_nothing_discarded(
    short_tmp: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    made = coding_on(served(short_tmp, held=True), tmp_path / "copies").served
    workspace = workspace_of(made.parts.coding)
    # A copy no run holds, so only the turn going on keeps it.
    assert isinstance(
        asyncio.run(workspace.create(ONE, code_request(), AT)), WorkspaceHandle
    )
    path = made.folder / SOCKET_FILE

    async def scene_() -> object:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("/code shop Add a discount.")
        await until(lambda: made.model.begun == 1, "call the model")
        asking = ask_discard(path, ONE, None, None, FRAME_BYTES)
        discarding = asyncio.ensure_future(asking)
        await asyncio.sleep(0.05)
        stop_politely()
        assert await ended(running) == 0
        answer = await discarding
        # Time for a discard left waiting to begin, were it not ended.
        await asyncio.sleep(0.1)
        return answer

    assert asyncio.run(scene_()) == Unanswered()
    assert state_of(workspace, ONE) == "ready"
    ended_early = (
        f"A discard of workspace {ONE} was ended, before it began or part way."
    )
    assert ended_early in caplog.messages


def asked_of_service(made: ServedService) -> object:
    """Ask the running service to discard ONE, and give its answer."""
    path = made.folder / SOCKET_FILE

    async def scene_() -> object:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(path.exists, "open its socket")
        answer = await ask_discard(path, ONE, None, None, FRAME_BYTES)
        stop_politely()
        assert await ended(running) == 0
        return answer

    return asyncio.run(scene_())


def test_the_running_service_refuses_a_discard_with_coding_off(
    short_tmp: Path, tmp_path: Path
) -> None:
    assert asked_of_service(served(short_tmp)) == Refused(NO_CODE_SETTINGS)
    # A git that refuses coding sessions refuses a discard too.
    made = coding_on(served(short_tmp), tmp_path / "copies", "Made-up git problem.")
    assert asked_of_service(made.served) == Refused("Made-up git problem.")


def test_a_discard_is_refused_until_the_open_runs_are_noted(
    short_tmp: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = coding_on(served(short_tmp, paired=False), tmp_path / "copies").served
    noting = asyncio.Event()

    async def held_back(log: EventLog, ledger: EffectLedger) -> object:
        await noting.wait()
        return await unfinished_work(log, ledger)

    monkeypatch.setattr(worker_module, "unfinished_work", held_back)
    path = made.folder / SOCKET_FILE

    async def scene_() -> object:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(path.exists, "open its socket")
        # The workers are made before the open runs are noted.
        await asyncio.sleep(0.05)
        answer = await ask_discard(path, ONE, None, None, FRAME_BYTES)
        noting.set()
        stop_politely()
        assert await ended(running) == 0
        return answer

    assert asyncio.run(scene_()) == Refused(RUNS_NOT_READ)


async def holders_given(path: Path) -> dict[str, str]:
    """The holders the running service gives."""
    holders = await ask_holders(path, FRAME_BYTES)
    assert isinstance(holders, dict), holders
    return holders


@pytest.mark.parametrize(
    ("words", "said"),
    [
        (["discard"], "lamplighter code discard needs a workspace id."),
        (
            ["discard", ONE, "--base", "main"],
            "lamplighter code discard takes no --base or --private.",
        ),
    ],
)
def test_main_refuses_discard_words_that_do_not_fit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], words: list[str], said: str
) -> None:
    settings = settings_for(tmp_path)
    put_in_use(settings)
    assert main(["--config", str(settings), "code", *words]) == 2
    assert capsys.readouterr().err == f"{said}\n"


@pytest.mark.parametrize(
    ("workspace_id", "said"),
    [
        ("../x", "The workspace id '../x' breaks the id rule."),
        (ONE, NO_DISCARD_SERVICE),
    ],
)
def test_main_hands_the_workspace_named_to_the_discard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    workspace_id: str,
    said: str,
) -> None:
    settings = settings_for(tmp_path)
    put_in_use(settings)
    with_code = coded(tmp_path, "2.47.1")

    async def active(*_: object) -> Config:
        return with_code

    monkeypatch.setattr(main_module, "active_config", active)
    assert main(["--config", str(settings), "code", "discard", workspace_id]) == 1
    assert capsys.readouterr() == ("", f"{said}\n")


def test_the_command_asks_its_question_on_the_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []

    def typed(question: str) -> str:
        asked.append(question)
        if len(asked) > 1:
            raise EOFError
        return ONE

    monkeypatch.setattr("builtins.input", typed)
    parts = main_module.code_parts(coded(tmp_path, "2.47.1"))
    assert parts.ask(DISCARD_QUESTION) == ONE
    assert parts.ask(DISCARD_QUESTION) is None
    assert asked == [DISCARD_QUESTION, DISCARD_QUESTION]
