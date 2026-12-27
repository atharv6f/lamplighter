"""You discard a working copy on the link, as you were shown it, with no turn on."""

import asyncio
import dataclasses
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import pytest

from lamplighter.app.link import OwnParts
from lamplighter.app.link.coding import ACTS
from lamplighter.app.link.copy_discard import (
    DISCARDED,
    HELD,
    HOLDERS_UNKNOWN,
    NAME_DIFFERS,
    NO_COPY,
    NOT_DISCARDED,
    NOT_READ,
    SAVED_SINCE,
    UNFINISHED,
)
from lamplighter.app.link.link_coding import LinkCoding
from lamplighter.app.link.quiet_lanes import QuietLanes
from lamplighter.app.worker_lanes import WorkerLanes
from lamplighter.core import Worker
from lamplighter.ports import Failure, WorkspaceHandle
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.fake_clock import FakeClock
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.link.copies_kit import (
    FIRST,
    GIT_GONE,
    SECOND,
    THIRD,
    CopiesBench,
    copies_bench,
    failing,
)
from tests.link.test_quiet_lanes import Lane

HOLDER = "s" + "1" * 16
OLD_WORDS = {"notes.txt": b"made-up first words\n"}
NEW_WORDS = {"notes.txt": b"made-up second words\n"}
LEFT_RUNNING = Failure(
    kind="unavailable",
    effect="none",
    message="a made-up process may still run.",
    source="made-up",
)


@dataclass
class DiscardBench:
    """Made-up copies, who holds them, and a runner with coding's acts."""

    chat: ChatBench
    copies: CopiesBench
    root: Path

    def discard(
        self,
        workspace: str = FIRST,
        commit: str | None = None,
        name_typed: str | None = None,
        request_id: str = "req-1",
    ) -> object:
        params = records.CopyDiscardParams(
            workspace=workspace,
            commit=commit,
            name_typed=workspace if name_typed is None else name_typed,
            request_id=request_id,
        )
        return run(self.chat.runner(ACTS).run("copy.discard", params, CLIENT))

    def state(self, workspace_id: str = FIRST) -> str:
        infos = run(self.copies.workspace.workspaces())
        assert not isinstance(infos, Failure), infos
        found = {info.workspace_id: info for info in infos}
        return found[workspace_id].state

    def with_lanes(self, lanes: QuietLanes) -> None:
        own = OwnParts([self._coding(), lanes])
        self.chat.context = dataclasses.replace(self.chat.context, own=own)

    def _coding(self) -> LinkCoding:
        return self.copies.context().own.get(LinkCoding)


@pytest.fixture
def bench(tmp_path: Path) -> DiscardBench:
    made = DiscardBench(chat_bench(tmp_path), copies_bench(tmp_path / "work"), tmp_path)
    # With no lanes, as in a test with no worker, the work runs at once.
    made.with_lanes(QuietLanes(workers=lambda: None, working=tuple, clock=FakeClock()))
    return made


def _saved(
    bench: DiscardBench, handle: WorkspaceHandle, files: dict[str, bytes]
) -> str:
    commit = bench.copies.save(handle, files).commit
    assert commit is not None
    return commit


def _refused(found: object, reason: str, text: str) -> Refusal:
    assert isinstance(found, Refusal), found
    assert (found.reason, found.message.text) == (reason, text), found
    return found


def test_a_copy_goes_when_its_newest_save_is_the_one_you_were_shown(
    bench: DiscardBench,
) -> None:
    commit = _saved(bench, bench.copies.make(FIRST), OLD_WORDS)

    answer = bench.discard(commit=commit)

    assert isinstance(answer, dict), answer
    assert isinstance(answer["at_pos"], int)
    assert bench.state() == "discarded"
    assert bench.chat.requests() == 1
    # A repeat of the same request gives the saved answer, and no second discard.
    assert bench.discard(commit=commit) == answer


def test_a_copy_with_no_save_goes_when_you_were_shown_none(
    bench: DiscardBench,
) -> None:
    bench.copies.make(FIRST)

    assert isinstance(bench.discard(), dict)
    assert bench.state() == "discarded"


def test_a_typed_name_that_is_not_the_copys_discards_nothing(
    bench: DiscardBench,
) -> None:
    bench.copies.make(FIRST)

    _refused(bench.discard(name_typed=SECOND), "name_differs", NAME_DIFFERS)
    assert bench.state() == "ready"
    assert bench.chat.requests() == 0


def test_a_copy_saved_since_you_were_shown_it_stays(bench: DiscardBench) -> None:
    handle = bench.copies.make(FIRST)
    shown = _saved(bench, handle, OLD_WORDS)
    _saved(bench, handle, NEW_WORDS)

    _refused(bench.discard(commit=shown), "changed_since_shown", SAVED_SINCE)
    # Shown with no save, and saved since.
    _refused(bench.discard(), "changed_since_shown", SAVED_SINCE)
    assert bench.state() == "ready"


def test_a_copy_an_open_run_holds_stays(bench: DiscardBench) -> None:
    bench.copies.make(FIRST)
    bench.copies.holders = {FIRST: HOLDER}

    _refused(bench.discard(), "copy_held", HELD.format(session=HOLDER))
    bench.copies.holders = None
    _refused(bench.discard(), "not_ready", HOLDERS_UNKNOWN)
    assert bench.state() == "ready"


def test_a_copy_that_is_not_there_is_no_such(bench: DiscardBench) -> None:
    _refused(bench.discard(), "no_such", NO_COPY)
    _refused(bench.discard("../" + FIRST), "no_such", NO_COPY)
    bench.copies.make(FIRST)
    bench.copies.coding_on = False
    _refused(bench.discard(), "no_such", NO_COPY)


def test_a_bad_id_is_no_such_before_the_copies_are_read(bench: DiscardBench) -> None:
    bench.copies.workspace.workspaces = failing(GIT_GONE)  # type: ignore[method-assign]

    _refused(bench.discard("../" + FIRST), "no_such", NO_COPY)


def test_a_copy_discarded_already_is_no_such(bench: DiscardBench) -> None:
    bench.copies.make(FIRST)
    assert isinstance(bench.discard(request_id="req-1"), dict)

    _refused(bench.discard(request_id="req-2"), "no_such", DISCARDED)


def test_a_copy_a_stop_cut_off_is_no_such(bench: DiscardBench) -> None:
    (bench.root / "work" / "copies" / THIRD).mkdir(parents=True)

    _refused(bench.discard(THIRD), "no_such", UNFINISHED)


def test_copies_that_cannot_be_read_discard_nothing(bench: DiscardBench) -> None:
    workspace = bench.copies.workspace
    bench.copies.make(FIRST)
    workspace.newest = failing(GIT_GONE)  # type: ignore[method-assign]

    _refused(bench.discard(), "not_ready", NOT_READ.format(message="git is gone."))
    workspace.workspaces = failing(GIT_GONE)  # type: ignore[method-assign]
    _refused(bench.discard(), "not_ready", NOT_READ.format(message="git is gone."))
    assert bench.chat.requests() == 0


def test_a_discard_that_leaves_a_process_says_so_and_the_repeat_is_no_such(
    bench: DiscardBench,
) -> None:
    bench.copies.make(FIRST)
    bench.copies.workspace.end_failure = LEFT_RUNNING

    told = bench.discard()

    message = f"Workspace {FIRST} is discarded, but a made-up process may still run."
    found = _refused(told, "not_ready", NOT_DISCARDED.format(message=message))
    assert found.effect == "done"
    assert bench.state() == "discarded"
    # Nothing was noted, so the repeat plans again and finds the copy gone.
    _refused(bench.discard(), "no_such", DISCARDED)


def test_a_discard_is_refused_in_safe_mode(bench: DiscardBench) -> None:
    bench.copies.make(FIRST)
    bench.chat.service.safe = True

    found = bench.discard()

    assert isinstance(found, Refusal), found
    assert found.reason == "safe_mode"
    assert bench.state() == "ready"


def test_a_turn_going_on_too_long_discards_nothing(bench: DiscardBench) -> None:
    bench.copies.make(FIRST)
    chat, code = Lane(), Lane()
    lanes = WorkerLanes({"chat": cast(Worker, chat), "code": cast(Worker, code)})
    bench.with_lanes(
        QuietLanes(workers=lambda: lanes, working=lambda: (), clock=FakeClock())
    )

    async def scene() -> object:
        async with code.turn:
            params = records.CopyDiscardParams(
                workspace=FIRST, commit=None, name_typed=FIRST, request_id="req-1"
            )
            return await bench.chat.runner(ACTS).run("copy.discard", params, CLIENT)

    found = asyncio.run(scene())

    assert isinstance(found, Refusal), found
    assert found.reason == "work_going_on"
    assert bench.state() == "ready"
    assert bench.chat.requests() == 0
    # With the lanes quiet, the same request discards the copy.
    assert isinstance(bench.discard(), dict)
    assert bench.state() == "discarded"
