"""`lamplighter code discard`: your typed yes, then the service discards the copy.

The command runs against a made-up service on the owner link, which
answers as the test says, and then against the whole service with coding
on. The service's own checks are tested with the link's handler.
"""

import asyncio
import dataclasses
import io
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path

import pytest

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryWorkspace
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app import link_copies
from lamplighter.app import main as main_module
from lamplighter.app.code_commands import (
    ALREADY_DISCARDED,
    DISCARD_GOES,
    DISCARD_QUESTION,
    DISCARD_UNANSWERED,
    DISCARD_WAITS,
    HELD,
    NO_DISCARD_SERVICE,
    NOT_TAKEN,
    NOTHING_DISCARDED,
    discard_workspace,
)
from lamplighter.app.coding_parts import CodingBuild
from lamplighter.app.config import Config
from lamplighter.app.link.copy_discard import SAVED_SINCE
from lamplighter.app.link_copies import (
    DISCARDED,
    HOLDERS_UNKNOWN,
    Refused,
    Unanswered,
    copy_holders,
    discard_copy,
)
from lamplighter.app.main import main
from lamplighter.app.service import run_service
from lamplighter.core import NoCoding
from lamplighter.ports import (
    Failure,
    Snapshot,
    WorkspaceHandle,
    owner_wire,
    session_workspace_id,
)
from lamplighter.ports import owner_records as records
from tests.config_kit import put_in_use
from tests.owner_link.samples import sample_record
from tests.played_service import Frame, Played, with_server, write
from tests.service_kit import (
    ended,
    served,
    stop_politely,
    until,
    until_in_time,
    wired_as_main,
)
from tests.terminal_kit import Keyboard, Screen
from tests.test_code_command import parts_on
from tests.test_code_diff import SavedWorkspace
from tests.test_coding_build import coded
from tests.test_coding_parts import coding_on
from tests.test_link_status import HELLOED, made_up, refused
from tests.test_store_commands import settings_for
from tests.workspace_kit import CODE_RULES, REPOS, code_request

ONE = "w" + "1" * 16
TWO = "w" + "2" * 16
AT = "2026-11-26T07:30:00.000Z"
UNANSWERED = DISCARD_UNANSWERED.format(workspace_id=ONE)
GONE: Frame = {"result": {"at_pos": 0}}


def made_copy(folder: Path) -> InMemoryWorkspace:
    """A workspace with one copy of the made-up repository, made as ONE."""
    workspace = InMemoryWorkspace(folder, REPOS, {"shop": CODE_RULES})
    made = asyncio.run(workspace.create(ONE, code_request(), AT))
    assert isinstance(made, WorkspaceHandle), made
    return workspace


def copies(holders: Mapping[str, str], known: bool = True) -> Frame:
    """Give the answer of `copy.list` with a copy held by each of `holders`."""
    held = tuple(
        dataclasses.replace(sample_record(records.Copy), id=copy, held_by=session)
        for copy, session in holders.items()
    )
    free = dataclasses.replace(sample_record(records.Copy), id=TWO, held_by=None)
    listed = records.CopyListReturns(
        copies=(*held, free), holders_known=known, rev="made-up-rev", at_pos=0
    )
    return {"result": owner_wire.to_wire(listed)}


def service(
    path: Path, discard: Frame | None = GONE, **more: Frame
) -> dict[str, Frame]:
    """Give the answers of a made-up service with no copy held."""
    answers: dict[str, Frame] = {**HELLOED, "copy.list": copies({}), **more}
    if discard is not None:
        answers["copy.discard"] = discard
    return answers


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
    parts = dataclasses.replace(
        parts_on(path, keyboard, screen, errs), ask=typed, ids=CountingIds("discard")
    )
    try:
        code = serve(discard_workspace(workspace, workspace_id, parts))
    finally:
        keyboard.done()
    return code, screen.getvalue(), errs.getvalue()


def on(
    path: Path, answers: Mapping[str, Frame]
) -> tuple[Callable[[Awaitable[int]], int], list[Frame]]:
    """Serve the command with a made-up service, and give the calls it heard."""
    played = made_up(path, answers)
    return (lambda command: asyncio.run(with_server(played, command))), played.frames


def no_service(command: Awaitable[int]) -> int:
    """Run the command with nothing at the socket."""

    async def run() -> int:
        return await command

    return asyncio.run(run())


def calls(frames: list[Frame]) -> list[object]:
    """Give the method of each call heard."""
    return [frame.get("method") for frame in frames]


def discard_params(frames: list[Frame]) -> list[object]:
    """Give the params of each `copy.discard` heard."""
    return [
        frame.get("params") for frame in frames if frame.get("method") == "copy.discard"
    ]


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
    path = short_tmp / SOCKET_FILE
    serve, heard = on(path, service(path))
    typed = Typed(ONE)
    code, out, err = discarded(path, workspace, typed, serve)
    assert (code, err) == (0, "")
    assert out == (
        f"The newest save of workspace {ONE} changes 2 files:"
        " 2 lines added and 0 removed.\n"
        f"{DISCARD_GOES}\n{DISCARD_WAITS}\n{DISCARDED.format(workspace_id=ONE)}\n"
    )
    assert typed.asked == [DISCARD_QUESTION]
    assert calls(heard) == ["link.hello", "copy.list", "link.hello", "copy.discard"]
    # The yes is for the save you were shown, with the id as you typed it.
    (params,) = discard_params(heard)
    assert isinstance(params, dict)
    assert {key: params[key] for key in ("workspace", "commit", "name_typed")} == {
        "workspace": ONE,
        "commit": saved.commit,
        "name_typed": ONE,
    }
    # Each discard is a new request, with an id of its own.
    assert params["request_id"] == "discard-0001"


def test_one_file_and_one_line_are_said_as_one(short_tmp: Path, tmp_path: Path) -> None:
    workspace = made_copy(tmp_path)
    handle = asyncio.run(workspace.create(ONE, code_request(), AT))
    assert isinstance(handle, WorkspaceHandle)
    (Path(handle.folder) / "notes.txt").write_text("one\n")
    assert isinstance(asyncio.run(workspace.diff(ONE, AT)), Snapshot)
    path = short_tmp / SOCKET_FILE
    serve, _ = on(path, service(path))
    _, out, _ = discarded(path, workspace, Typed(None), serve)
    assert out.splitlines()[0] == (
        f"The newest save of workspace {ONE} changes 1 file:"
        " 1 line added and 0 removed."
    )


def test_a_copy_already_discarded_is_said_to_be_and_nothing_is_asked(
    short_tmp: Path, tmp_path: Path
) -> None:
    workspace = made_copy(tmp_path)
    assert asyncio.run(workspace.discard(ONE)) is None
    path = short_tmp / SOCKET_FILE
    serve, heard = on(path, service(path))
    typed = Typed(ONE)
    code, out, err = discarded(path, workspace, typed, serve)
    assert (code, err) == (0, "")
    assert out == f"{ALREADY_DISCARDED.format(workspace_id=ONE)}\n"
    assert typed.asked == []
    assert discard_params(heard) == []


def test_no_line_typed_discards_nothing(short_tmp: Path, tmp_path: Path) -> None:
    workspace = made_copy(tmp_path)
    path = short_tmp / SOCKET_FILE
    serve, heard = on(path, service(path))
    code, out, err = discarded(path, workspace, Typed(None), serve)
    assert (code, err) == (0, "")
    assert out == (
        f"Workspace {ONE} has no save yet.\n{DISCARD_GOES}\n{NOTHING_DISCARDED}\n"
    )
    assert discard_params(heard) == []


def test_a_line_that_is_not_the_id_is_sent_and_the_service_refuses_it(
    short_tmp: Path, tmp_path: Path
) -> None:
    workspace = made_copy(tmp_path)
    path = short_tmp / SOCKET_FILE
    differs = refused("name_differs", "Made-up: not its name.")
    serve, heard = on(path, service(path, discard=differs))
    code, out, err = discarded(path, workspace, Typed(f" {ONE}"), serve)
    assert (code, err) == (1, "Made-up: not its name.\n")
    assert out.endswith(f"{DISCARD_WAITS}\n")
    (params,) = discard_params(heard)
    assert isinstance(params, dict) and params["name_typed"] == f" {ONE}"


def test_a_copy_an_open_run_holds_is_refused_before_you_are_asked(
    short_tmp: Path, tmp_path: Path
) -> None:
    workspace = made_copy(tmp_path)
    path = short_tmp / SOCKET_FILE
    held = service(path, **{"copy.list": copies({ONE: "s" * 64})})
    serve, heard = on(path, held)
    typed = Typed(ONE)
    code, out, err = discarded(path, workspace, typed, serve)
    assert (code, out) == (1, "")
    assert err == HELD.format(workspace_id=ONE, session_id="s" * 64) + "\n"
    assert typed.asked == []
    assert discard_params(heard) == []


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
    unknown = service(path, **{"copy.list": copies({}, known=False)})
    serve, _ = on(path, unknown)
    assert discarded(path, workspace, typed, serve) == (1, "", f"{HOLDERS_UNKNOWN}\n")
    assert typed.asked == []


def test_a_save_that_did_not_go_through_is_said_and_reads_as_no_save(
    short_tmp: Path, tmp_path: Path
) -> None:
    refused_save = Snapshot(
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
    workspace = SavedWorkspace(tmp_path, refused_save)
    path = short_tmp / SOCKET_FILE
    serve, heard = on(path, service(path))
    code, out, err = discarded(path, workspace, Typed(ONE), serve)
    assert (code, err) == (0, "")
    assert out.splitlines()[0] == (
        f"The newest save of workspace {ONE} did not go through."
    )
    (params,) = discard_params(heard)
    assert isinstance(params, dict) and params["commit"] is None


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
    serve, _ = on(path, service(path))
    code, out, err = discarded(path, workspace, typed, serve, workspace_id=TWO)
    assert (code, out) == (1, "")
    assert err == f"Workspace {TWO} was not made by the harness.\n"
    assert typed.asked == []


def test_a_discard_refused_says_the_service_s_words(
    short_tmp: Path, tmp_path: Path
) -> None:
    workspace = made_copy(tmp_path)
    path = short_tmp / SOCKET_FILE
    serve, _ = on(path, service(path, discard=refused("copy_held", "Made up.")))
    code, out, err = discarded(path, workspace, Typed(ONE), serve)
    assert (code, err) == (1, "Made up.\n")
    assert out.endswith(f"{DISCARD_GOES}\n{DISCARD_WAITS}\n")


def test_a_service_that_ends_before_it_answers_leaves_the_discard_unknown(
    short_tmp: Path, tmp_path: Path
) -> None:
    workspace = made_copy(tmp_path)
    path = short_tmp / SOCKET_FILE
    answers = service(path, discard=None)

    async def ends(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        while (call := await played.read(reader)) is not None:
            method = call.get("method")
            if method == "copy.discard":
                # The service ends with no answer: nothing says whether it went.
                return
            assert isinstance(method, str)
            write(writer, {"jsonrpc": "2.0", "id": call.get("id"), **answers[method]})
            await writer.drain()

    played = Played(path, ends)
    code, out, err = discarded(
        path,
        workspace,
        Typed(ONE),
        lambda command: asyncio.run(with_server(played, command)),
    )
    assert (code, err) == (1, f"{UNANSWERED}\n")
    assert out.endswith(f"{DISCARD_GOES}\n{DISCARD_WAITS}\n")


def test_a_list_left_unanswered_or_unread_is_said(
    short_tmp: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(link_copies, "ASK_S", 0.05)
    workspace = made_copy(tmp_path)
    path = short_tmp / SOCKET_FILE
    unread: Frame = {"result": {"copies": 7}}
    for answers in (HELLOED, {**HELLOED, "copy.list": unread}):
        serve, _ = on(path, answers)
        assert discarded(path, workspace, Typed(ONE), serve) == (
            1,
            "",
            f"{NOT_TAKEN}\n",
        )


def test_a_turn_going_on_is_waited_for_with_the_same_request(short_tmp: Path) -> None:
    path = short_tmp / SOCKET_FILE
    answers = [
        refused("work_going_on", "Made-up turn."),
        refused("work_going_on", "Made-up turn."),
        GONE,
    ]

    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        while (call := await played.read(reader)) is not None:
            method = call.get("method")
            found = HELLOED["link.hello"] if method == "link.hello" else answers.pop(0)
            write(writer, {"jsonrpc": "2.0", "id": call.get("id"), **found})
            await writer.drain()

    played = Played(path, answer)
    asking = discard_copy(path, ONE, None, ONE, "req-1")
    assert asyncio.run(with_server(played, asking)) == DISCARDED.format(
        workspace_id=ONE
    )
    sent = discard_params(played.frames)
    assert len(sent) == 3 and all(each == sent[0] for each in sent)


def test_the_client_says_no_service_for_a_discard_with_nothing_at_the_socket(
    short_tmp: Path,
) -> None:
    asking = discard_copy(short_tmp / "none.sock", ONE, None, ONE, "req-1")
    assert asyncio.run(asking) is None
    played = made_up(
        short_tmp / SOCKET_FILE, {"link.hello": refused("not_ready", "Made-up start.")}
    )
    asking = discard_copy(played.path, ONE, None, ONE, "req-1")
    assert asyncio.run(with_server(played, asking)) == Refused("Made-up start.")


def workspace_of(coding: CodingBuild | NoCoding) -> InMemoryWorkspace:
    """The copies the service's coding works in, as the test made them."""
    assert isinstance(coding, CodingBuild)
    assert isinstance(coding.workspace, InMemoryWorkspace)
    return coding.workspace


def state_of(workspace: InMemoryWorkspace, workspace_id: str) -> str:
    """The copy's state, as its workspace lists it."""
    infos = asyncio.run(workspace.workspaces())
    assert not isinstance(infos, Failure)
    return {info.workspace_id: info.state for info in infos}[workspace_id]


async def holders_given(path: Path) -> dict[str, str]:
    """The holders the running service gives."""
    holders = await copy_holders(path)
    assert isinstance(holders, dict), holders
    return holders


def test_the_running_service_discards_a_copy_once_its_run_has_ended(
    short_tmp: Path, tmp_path: Path
) -> None:
    made = wired_as_main(
        coding_on(served(short_tmp, held=True), tmp_path / "copies").served
    )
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
        early = asyncio.ensure_future(discard_copy(path, copy, None, copy, "req-1"))
        await asyncio.sleep(0.05)
        waited = not early.done()
        made.model.release()
        await until_in_time(early.done, made.clock, "answer the discard")
        newest = await workspace.newest(copy)
        assert isinstance(newest, Snapshot)
        later = await discard_copy(path, copy, newest.commit, copy, "req-2")
        stop_politely()
        assert await ended(running) == 0
        return copy, holders[copy], waited, early.result(), later

    copy, holder, waited, early, later = asyncio.run(scene_())
    assert copy == session_workspace_id(holder)
    assert waited
    assert early == Refused(SAVED_SINCE)
    assert later == DISCARDED.format(workspace_id=copy)
    assert state_of(workspace, copy) == "discarded"


def test_a_stop_ends_a_discard_waiting_for_a_turn_with_nothing_discarded(
    short_tmp: Path, tmp_path: Path
) -> None:
    made = wired_as_main(
        coding_on(served(short_tmp, held=True), tmp_path / "copies").served
    )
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
        discarding = asyncio.ensure_future(discard_copy(path, ONE, None, ONE, "req-1"))
        await asyncio.sleep(0.05)
        stop_politely()
        assert await ended(running) == 0
        return await discarding

    # The stop ends the discard as a kill would, before the turn ends.
    assert asyncio.run(scene_()) == Unanswered()
    assert state_of(workspace, ONE) == "ready"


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
