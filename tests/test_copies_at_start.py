"""The service at its start: discards a kill cut off finished, unused copies named."""

import asyncio
import dataclasses
import io
import logging
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryWorkspace
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app.code_commands import start_coding
from lamplighter.app.coding_parts import CodingBuild
from lamplighter.app.copies_at_start import (
    UNUSED,
    end_left_processes,
    finish_discards,
    log_unused,
)
from lamplighter.app.link_status import ask_status
from lamplighter.app.service import run_service
from lamplighter.core.status_text import NOT_COUNTED_LINE, SAFE_LINE
from lamplighter.ports import (
    Failure,
    WorkspaceHandle,
    WorkspaceInfo,
    session_workspace_id,
)
from tests.service_kit import ended, served, stop_politely, until, wired_to_watch
from tests.terminal_kit import Keyboard, Screen
from tests.test_code_command import parts_on
from tests.test_coding_parts import coding_on, runs_started
from tests.test_safe_mode import safe_start
from tests.workspace_kit import CODE_RULES, REPOS, code_request

ONE = "w" + "1" * 16
TWO = "w" + "2" * 16
THREE = "w" + "3" * 16
AT = "2026-11-26T07:35:10.000Z"


def made_copies(folder: Path, *workspace_ids: str) -> InMemoryWorkspace:
    """A workspace with a copy of the made-up repository for each id."""
    workspace = InMemoryWorkspace(folder, REPOS, {"shop": CODE_RULES})
    for workspace_id in workspace_ids:
        made = asyncio.run(workspace.create(workspace_id, code_request(), AT))
        assert isinstance(made, WorkspaceHandle), made
    return workspace


def cut_off_discard(
    workspace: InMemoryWorkspace, folder: Path, workspace_id: str
) -> Path:
    """Discard a copy, then put its folder back, as a kill part way leaves it."""
    assert asyncio.run(workspace.discard(workspace_id)) is None
    left = folder / "copies" / workspace_id
    left.mkdir(parents=True)
    (left / "half.txt").write_text("a removal cut off\n")
    return left


def listed(workspace: InMemoryWorkspace) -> tuple[WorkspaceInfo, ...]:
    """Give the list of copies, which must read."""
    infos = asyncio.run(workspace.workspaces())
    assert not isinstance(infos, Failure)
    return infos


def test_a_discard_a_kill_cut_off_is_finished(tmp_path: Path) -> None:
    workspace = made_copies(tmp_path, ONE, TWO)
    left = cut_off_discard(workspace, tmp_path, ONE)
    asyncio.run(finish_discards(workspace, listed(workspace)))
    assert not left.exists()
    # A ready copy is left as it was.
    assert (tmp_path / "copies" / TWO).is_dir()
    assert [info.state for info in listed(workspace)] == ["discarded", "ready"]


def test_the_processes_of_each_copy_not_discarded_are_ended(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    workspace = made_copies(tmp_path, ONE, TWO, THREE)
    workspace.end_failure = Failure(
        kind="unavailable", effect="unknown", message="One still ran.", source="test"
    )
    # Its wall stays up, for the start's run of its discard to end again.
    discarded = asyncio.run(workspace.discard(TWO))
    assert isinstance(discarded, Failure)
    (tmp_path / "copies" / "w-left").mkdir()
    workspace.walls_up.add("w-left")
    workspace.processes_ended.clear()
    with caplog.at_level(logging.WARNING):
        asyncio.run(end_left_processes(workspace, listed(workspace)))
    # A copy no create finished is ended too; a discarded one is its
    # discard's to end.
    assert workspace.processes_ended == [ONE, THREE, "w-left"]
    assert caplog.messages == [
        f"Processes left in workspace {name}: One still ran."
        for name in (ONE, THREE, "w-left")
    ]


class UndiscardableWorkspace(InMemoryWorkspace):
    """A workspace whose discards fail, as a folder that will not go does."""

    async def discard(self, workspace_id: str) -> None | Failure:
        """Fail, and remove nothing."""
        return Failure(
            kind="unavailable",
            effect="none",
            message=f"The folder of {workspace_id} could not be removed.",
            source="workspace",
        )


def test_a_discard_that_fails_is_logged_and_left_for_the_next_start(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    workspace = made_copies(tmp_path, ONE)
    cut_off_discard(workspace, tmp_path, ONE)
    failing = UndiscardableWorkspace(tmp_path, REPOS, {"shop": CODE_RULES})
    with caplog.at_level(logging.WARNING):
        asyncio.run(finish_discards(failing, listed(workspace)))
    # The record stays discarded, so the next start asks again.
    assert [info.state for info in listed(workspace)] == ["discarded"]
    assert caplog.messages == [
        f"The discard of workspace {ONE} could not be finished:"
        f" The folder of {ONE} could not be removed."
    ]


def test_each_ready_copy_no_open_run_holds_is_logged_and_counted(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    workspace = made_copies(tmp_path, ONE, TWO, THREE)
    assert asyncio.run(workspace.discard(THREE)) is None
    # A folder no create finished is not a copy you can carry on in.
    (tmp_path / "copies" / ("w" + "4" * 16)).mkdir()
    with caplog.at_level(logging.INFO):
        count = log_unused(listed(workspace), {TWO: "sess-coding"})
    assert count == 1
    assert caplog.messages == [UNUSED.format(workspace_id=ONE, repo="shop")]


async def counted_status(path: Path) -> str | None:
    """Ask for the status until it no longer says the copies are not counted."""
    status: str | None = None
    for _ in range(200):
        status = await ask_status(path)
        if status is not None and NOT_COUNTED_LINE not in status.splitlines():
            break
        await asyncio.sleep(0.01)
    return status


class UnlistedWorkspace(InMemoryWorkspace):
    """A workspace whose list cannot be read."""

    async def workspaces(self) -> tuple[WorkspaceInfo, ...] | Failure:
        """Fail, as a record that does not parse does."""
        return Failure(
            kind="unavailable",
            effect="none",
            message="The record of a workspace cannot be read.",
            source="workspace",
        )


def test_copies_that_cannot_be_listed_at_the_start_are_said_not_counted(
    short_tmp: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    made = coding_on(served(short_tmp, paired=False), tmp_path / "copies").served
    coding = made.parts.coding
    assert isinstance(coding, CodingBuild)
    unlisted = UnlistedWorkspace(tmp_path / "copies", REPOS, {"shop": CODE_RULES})
    parts = dataclasses.replace(
        made.parts, coding=dataclasses.replace(coding, workspace=unlisted)
    )
    path = made.folder / SOCKET_FILE

    async def play() -> str | None:
        running = asyncio.ensure_future(run_service(made.config, parts))
        await until(path.exists, "open its socket")
        await until(
            lambda: "The workspaces could not be read at start" in caplog.text,
            "say the list failed",
        )
        status = await ask_status(path)
        stop_politely()
        assert await ended(running) == 0
        return status

    with caplog.at_level(logging.WARNING):
        status = asyncio.run(play())
    assert status is not None
    assert NOT_COUNTED_LINE in status.splitlines()
    assert (
        "The workspaces could not be read at start:"
        " The record of a workspace cannot be read."
    ) in caplog.messages


def test_the_service_cleans_up_and_counts_the_copies_as_it_starts(
    short_tmp: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    copies = tmp_path / "copies"
    coded = coding_on(served(short_tmp, paired=False), copies)
    made = coded.served
    coding = made.parts.coding
    assert isinstance(coding, CodingBuild)
    workspace = coding.workspace
    path = made.folder / SOCKET_FILE

    async def play() -> str | None:
        assert isinstance(
            await workspace.create(ONE, code_request(), AT), WorkspaceHandle
        )
        assert isinstance(
            await workspace.create(TWO, code_request(), AT), WorkspaceHandle
        )
        assert await workspace.discard(TWO) is None
        left = copies / "copies" / TWO
        left.mkdir(parents=True)
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(path.exists, "open its socket")
        status = await counted_status(path)
        stop_politely()
        assert await ended(running) == 0
        return status

    with caplog.at_level(logging.INFO):
        status = asyncio.run(play())
    assert status is not None
    assert (
        "At the start, no open run was working in 1 workspace."
        " lamplighter code list shows it."
    ) in status.splitlines()
    assert UNUSED.format(workspace_id=ONE, repo="shop") in caplog.messages
    assert not (copies / "copies" / TWO).exists()
    # The ready copy's processes were ended as the service started.
    assert isinstance(workspace, InMemoryWorkspace)
    assert ONE in workspace.processes_ended


def test_a_copy_a_run_a_kill_left_open_holds_is_not_counted(
    short_tmp: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    made = coding_on(
        wired_to_watch(served(short_tmp, paired=False, held=True)), tmp_path / "copies"
    ).served
    coding = made.parts.coding
    assert isinstance(coding, CodingBuild)
    path = made.folder / SOCKET_FILE

    async def killed() -> None:
        # A run in its copy, cut off while it waits for the model.
        keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
        parts = parts_on(path, keyboard, screen, errs)
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(path.exists, "open its socket")
        chat = asyncio.ensure_future(start_coding("shop", None, False, parts))
        try:
            await until(lambda: screen.getvalue().endswith("> "), "show the prompt")
            keyboard.type(b"Add a discount.\n")
            await until(lambda: made.model.begun == 1, "call the model")
            running.cancel()
            chat.cancel()
            await asyncio.wait([running, chat])
        finally:
            keyboard.done()

    async def started_again() -> str | None:
        made_one = await coding.workspace.create(ONE, code_request(), AT)
        assert isinstance(made_one, WorkspaceHandle)
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(path.exists, "open its socket")
        status = await counted_status(path)
        stop_politely()
        assert await ended(running) == 0
        return status

    asyncio.run(killed())
    made.model.hold_again()
    with caplog.at_level(logging.INFO):
        status = asyncio.run(started_again())
    (started,) = runs_started(made.folder)
    held = session_workspace_id(started.session_id)
    assert status is not None
    assert (
        "At the start, no open run was working in 1 workspace."
        " lamplighter code list shows it."
    ) in status.splitlines()
    unused = [message for message in caplog.messages if "is not in use" in message]
    assert unused == [UNUSED.format(workspace_id=ONE, repo="shop")]
    assert held != ONE


class HeldList(InMemoryWorkspace):
    """A workspace whose first list, the start's, waits until the test lets it go."""

    def __init__(self, folder: Path) -> None:
        """Make it on `folder`, its first list held."""
        super().__init__(folder, REPOS, {"shop": CODE_RULES})
        self.listing = asyncio.Event()
        self.go_on = asyncio.Event()

    async def workspaces(self) -> tuple[WorkspaceInfo, ...] | Failure:
        """Hold the first list until let go, and give each later one at once."""
        # Only the start's seeing-to is slow: a status read lists the copies
        # too, for their mark, and a real list does not wait on the start.
        if not self.listing.is_set():
            self.listing.set()
            await self.go_on.wait()
        return await super().workspaces()


def test_no_coding_turn_begins_while_the_copies_are_seen_to(
    short_tmp: Path, tmp_path: Path
) -> None:
    made = coding_on(
        wired_to_watch(served(short_tmp, paired=False)), tmp_path / "copies"
    ).served
    coding = made.parts.coding
    assert isinstance(coding, CodingBuild)
    held: list[HeldList] = []
    path = made.folder / SOCKET_FILE

    async def play() -> int:
        # Made in the loop the service runs in, as its events must be.
        workspace = HeldList(tmp_path / "copies")
        held.append(workspace)
        parts = dataclasses.replace(
            made.parts, coding=dataclasses.replace(coding, workspace=workspace)
        )
        keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
        chat_parts = parts_on(path, keyboard, screen, errs)
        running = asyncio.ensure_future(run_service(made.config, parts))
        await until(path.exists, "open its socket")
        await until(workspace.listing.is_set, "list the copies")
        status = await ask_status(path)
        assert status is not None and NOT_COUNTED_LINE in status.splitlines()
        chat = asyncio.ensure_future(start_coding("shop", None, False, chat_parts))
        try:
            await until(lambda: screen.getvalue().endswith("> "), "show the prompt")
            keyboard.type(b"Add a discount.\n")
            # Long enough for a lane that did not wait to call the model.
            await asyncio.sleep(0.2)
            begun = made.model.begun
            workspace.go_on.set()
            await until(lambda: made.model.begun == 1, "call the model")
            keyboard.close()
            await asyncio.wait_for(chat, 5)
        finally:
            keyboard.done()
        stop_politely()
        assert await ended(running) == 0
        return begun

    assert asyncio.run(play()) == 0
    assert held


def test_safe_mode_counts_no_copies_and_says_nothing_of_them(
    short_tmp: Path, tmp_path: Path
) -> None:
    made = coding_on(safe_start(short_tmp), tmp_path / "copies").served
    path = made.folder / SOCKET_FILE

    async def play() -> str | None:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(path.exists, "open its socket")
        status = await ask_status(path)
        stop_politely()
        assert await ended(running) == 0
        return status

    status = asyncio.run(play())
    assert status is not None
    assert status.splitlines()[0] == SAFE_LINE
    assert NOT_COUNTED_LINE not in status.splitlines()
    assert "At the start" not in status


def test_the_tests_runs_left_are_cleared_at_the_start_and_problems_logged(
    short_tmp: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    made = coding_on(served(short_tmp, paired=False), tmp_path / "copies").served
    coding = made.parts.coding
    assert isinstance(coding, CodingBuild)
    cleared: list[str] = []

    async def clear_test_runs() -> tuple[str, ...]:
        cleared.append("cleared")
        return ("The tests' folder /made/up/checks/run-1 could not be removed.",)

    parts = dataclasses.replace(
        made.parts, coding=dataclasses.replace(coding, clear_test_runs=clear_test_runs)
    )

    async def play() -> None:
        running = asyncio.ensure_future(run_service(made.config, parts))
        await until(lambda: "A tests run left" in caplog.text, "log the run left")
        stop_politely()
        assert await ended(running) == 0

    with caplog.at_level(logging.WARNING):
        asyncio.run(play())
    assert cleared == ["cleared"]
    assert (
        "A tests run left by the last service:"
        " The tests' folder /made/up/checks/run-1 could not be removed."
    ) in caplog.messages
