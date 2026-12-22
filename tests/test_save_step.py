"""A run in a copy saves it as it ends, and marks it when it reads outside text."""

import asyncio
import dataclasses
from collections.abc import Callable
from pathlib import Path

import pytest

from lamplighter.adapters import ScriptedBreak
from lamplighter.adapters.coding_tools import CodingTools
from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryTestRunner,
    InMemoryWorkspace,
)
from lamplighter.core.route_table import Route
from lamplighter.core.run_ending import TurnEnd
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_turn import run_turn
from lamplighter.core.run_view import RunView, view_of
from lamplighter.core.save_step import DIFF_TYPE, MOST_SAVED_FILES, saved_payload
from lamplighter.ports import (
    BlobHandle,
    ChangedFile,
    Event,
    Failure,
    Snapshot,
    TestJob,
    TestReport,
    ToolCallPart,
    WorkspaceHandle,
    WorkspaceInfo,
    from_stored,
)
from tests.ladder_kit import DOWN, FRONTIER, LADDER, LOCAL, SteeredHealth
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, asks
from tests.run_history import SESSION, SPEC, inbound
from tests.test_run_turn import FailingLog, ask
from tests.workspace_kit import (
    CODE_RULES,
    NOW,
    REPOS,
    code_request,
    ends_with_a_save,
)

ONE = "w" + "1" * 16
UNAVAILABLE = Failure(
    kind="unavailable", effect="none", message="The disk is gone.", source="made-up"
)


class FailingWorkspace(InMemoryWorkspace):
    """A workspace whose saves and marks fail as many times as given."""

    def __init__(self, root: Path, diffs: int = 0, marks: int = 0) -> None:
        super().__init__(root, REPOS, {"shop": CODE_RULES})
        self.diffs = diffs
        self.marks = marks

    async def diff(self, workspace_id: str, now: str) -> Snapshot | Failure:
        if self.diffs:
            self.diffs -= 1
            return UNAVAILABLE
        return await super().diff(workspace_id, now)

    async def mark_tainted(self, workspace_id: str) -> None | Failure:
        if self.marks:
            self.marks -= 1
            return UNAVAILABLE
        return await super().mark_tainted(workspace_id)


def copy_of(workspace: InMemoryWorkspace) -> WorkspaceHandle:
    made = asyncio.run(workspace.create(ONE, code_request(), NOW))
    assert isinstance(made, WorkspaceHandle), made
    return made


def in_copy(handle: WorkspaceHandle) -> RunSpec:
    return dataclasses.replace(
        SPEC, workspace=handle, work_dir=handle.folder, frozen=handle.frozen
    )


def loop_in(workspace: InMemoryWorkspace) -> tuple[Loop, RunSpec]:
    loop = in_memory(ModelByRequest(in_order(*[DONE] * 3)))
    return loop, in_copy(copy_of(workspace))


def types_of(events: tuple[Event, ...]) -> list[str]:
    return [event.type for event in events]


def one(events: tuple[Event, ...], kind: str) -> Event:
    (found,) = (event for event in events if event.type == kind)
    return found


def listed(workspace: InMemoryWorkspace) -> WorkspaceInfo:
    infos = asyncio.run(workspace.workspaces())
    assert not isinstance(infos, Failure), infos
    (info,) = infos
    return info


def test_a_run_in_a_copy_ends_with_a_save_of_what_it_changed(tmp_path: Path) -> None:
    workspace = InMemoryWorkspace(tmp_path, REPOS, {"shop": CODE_RULES})
    loop, spec = loop_in(workspace)
    assert spec.workspace is not None
    # What the run's calls would have written in the copy.
    Path(spec.workspace.folder, "shop", "sale.py").write_text("RATE = 2\n")

    async def scenario() -> tuple[Event, ...]:
        await ask(loop)
        ended = await run_turn(
            SESSION, spec, dataclasses.replace(loop.deps, workspace=workspace)
        )
        assert isinstance(ended, TurnEnd), ended
        return await loop.events(SESSION)

    events = asyncio.run(scenario())
    # The save is the last thing before the end, after the check.
    assert types_of(events)[-4:] == [
        "check_verdict",
        "workspace_saved",
        "reply_ready",
        "run_end",
    ]
    payload = one(events, "workspace_saved").payload
    newest = asyncio.run(workspace.newest(ONE))
    assert isinstance(newest, Snapshot), newest
    assert payload["commit"] == newest.commit
    assert payload["files"] == [
        {"path": "shop/sale.py", "status": "added", "added": 1, "removed": 0,
         "size": 9},
    ]  # fmt: skip
    assert (payload["file_count"], payload["added"], payload["removed"]) == (1, 1, 0)
    assert (payload["problem"], payload["failed"]) == (None, None)
    diff = from_stored(BlobHandle, payload["diff"])
    text = asyncio.run(loop.blobs.get(diff))
    assert text == newest.diff_text.encode("utf-8")
    assert "RATE = 2" in newest.diff_text


def test_a_save_that_fails_is_kept_as_failed_and_the_run_still_ends(
    tmp_path: Path,
) -> None:
    workspace = FailingWorkspace(tmp_path, diffs=1)
    loop, spec = loop_in(workspace)

    async def scenario() -> tuple[Event, ...]:
        await ask(loop)
        deps = dataclasses.replace(loop.deps, workspace=workspace)
        ended = await run_turn(SESSION, spec, deps)
        assert isinstance(ended, TurnEnd), ended
        return await loop.events(SESSION)

    events = asyncio.run(scenario())
    payload = one(events, "workspace_saved").payload
    assert payload["failed"] == "The disk is gone."
    assert (payload["commit"], payload["diff"], payload["files"]) == (None, None, [])
    assert types_of(events)[-2:] == ["reply_ready", "run_end"]
    # The reply's footer says the copy was not saved, and why.
    text = one(events, "reply_ready").payload["text"]
    assert isinstance(text, str)
    assert text.endswith(f"\n[Workspace {ONE}: not saved: The disk is gone.]")


def test_a_run_s_footer_names_what_its_save_holds(tmp_path: Path) -> None:
    workspace = InMemoryWorkspace(tmp_path, REPOS, {"shop": CODE_RULES})
    loop, spec = loop_in(workspace)
    assert spec.workspace is not None
    Path(spec.workspace.folder, "shop", "sale.py").write_text("RATE = 2\nCAP = 9\n")

    async def scenario() -> tuple[Event, ...]:
        await ask(loop)
        deps = dataclasses.replace(loop.deps, workspace=workspace)
        await run_turn(SESSION, spec, deps)
        return await loop.events(SESSION)

    text = one(asyncio.run(scenario()), "reply_ready").payload["text"]
    assert isinstance(text, str)
    line = f"[Workspace {ONE}: 1 file, +2 -0. Tests: not run on this snapshot.]"
    assert text.endswith(f"\n{line}")


def test_a_tainted_run_marks_its_copy_before_its_model_call(tmp_path: Path) -> None:
    workspace = InMemoryWorkspace(tmp_path, REPOS, {"shop": CODE_RULES})
    loop, spec = loop_in(workspace)

    async def scenario() -> tuple[Event, ...]:
        forwarded = dataclasses.replace(inbound("n1", "Forwarded."), outside=True)
        accepted = await loop.inbox.accept(forwarded)
        assert not isinstance(accepted, Failure), accepted
        deps = dataclasses.replace(loop.deps, workspace=workspace)
        ended = await run_turn(SESSION, spec, deps)
        assert isinstance(ended, TurnEnd), ended
        return await loop.events(SESSION)

    events = asyncio.run(scenario())
    kinds = types_of(events)
    assert kinds.index("workspace_marked") < kinds.index("model_request")
    marked = one(events, "workspace_marked").payload
    assert marked == {"workspace_id": ONE, "mark": "tainted"}
    assert listed(workspace).tainted
    assert not listed(workspace).private


def test_a_private_run_marks_its_copy_private(tmp_path: Path) -> None:
    workspace = InMemoryWorkspace(tmp_path, REPOS, {"shop": CODE_RULES})
    loop, spec = loop_in(workspace)
    private = dataclasses.replace(spec, private=True)

    async def scenario() -> tuple[Event, ...]:
        await ask(loop)
        deps = dataclasses.replace(loop.deps, workspace=workspace)
        await run_turn(SESSION, private, deps)
        return await loop.events(SESSION)

    events = asyncio.run(scenario())
    assert one(events, "workspace_marked").payload["mark"] == "private"
    assert listed(workspace).private
    assert not listed(workspace).tainted


def test_a_mark_that_fails_stops_the_turn_and_is_put_at_the_next(
    tmp_path: Path,
) -> None:
    workspace = FailingWorkspace(tmp_path, marks=1)
    loop, spec = loop_in(workspace)
    deps = dataclasses.replace(loop.deps, workspace=workspace)

    async def scenario() -> tuple[object, tuple[Event, ...], object]:
        forwarded = dataclasses.replace(inbound("n1", "Forwarded."), outside=True)
        await loop.inbox.accept(forwarded)
        first = await run_turn(SESSION, spec, deps)
        before = await loop.events(SESSION)
        second = await run_turn(SESSION, spec, deps)
        return first, before, second

    first, before, second = asyncio.run(scenario())
    # No model call was made on a copy whose record does not say it yet.
    assert first == UNAVAILABLE
    assert "model_request" not in types_of(before)
    assert isinstance(second, TurnEnd), second
    assert listed(workspace).tainted


def test_a_new_session_on_a_tainted_copy_is_tainted_from_its_start(
    tmp_path: Path,
) -> None:
    workspace = InMemoryWorkspace(tmp_path, REPOS, {"shop": CODE_RULES})
    asyncio.run(workspace.create(ONE, code_request(), NOW))
    asyncio.run(workspace.mark_tainted(ONE))
    # As the worker asks for the copy before each run.
    handle = copy_of(workspace)
    assert handle.tainted
    loop = in_memory(ModelByRequest(in_order(DONE)))

    async def scenario() -> tuple[Event, ...]:
        await ask(loop)
        deps = dataclasses.replace(loop.deps, workspace=workspace)
        await run_turn(SESSION, in_copy(handle), deps)
        return await loop.events(SESSION)

    events = asyncio.run(scenario())
    # The record says it already, so no mark is put again.
    assert "workspace_marked" not in types_of(events)
    view = view_of(events)
    assert isinstance(view, RunView), view
    assert view.tainted_from == one(events, "run_started").seq


# The ends the model step makes on its own.


def ended_by_the_model_step(
    tmp_path: Path, spec: RunSpec, frontier: str
) -> tuple[Event, ...]:
    workspace = InMemoryWorkspace(tmp_path, REPOS, {"shop": CODE_RULES})
    handle = copy_of(workspace)
    broken = Failure(kind="invalid_input", effect="none", message="Bad.", source="m")
    local = ModelByRequest(in_order(ScriptedBreak((), broken)))
    loop = in_memory(local)
    copy = dataclasses.replace(spec, workspace=handle, work_dir=handle.folder)

    async def scenario() -> tuple[Event, ...]:
        await ask(loop)
        deps = dataclasses.replace(
            loop.deps,
            models={LOCAL: local, FRONTIER: ModelByRequest(in_order(DONE))},
            health={frontier: SteeredHealth(DOWN)},
            workspace=workspace,
        )
        ended = await run_turn(SESSION, copy, deps)
        assert isinstance(ended, TurnEnd), ended
        return await loop.events(SESSION)

    return asyncio.run(scenario())


def test_a_run_with_no_model_up_saves_its_copy_before_its_end(tmp_path: Path) -> None:
    alone = dataclasses.replace(LADDER, routes=(Route("default", "always", (LOCAL,)),))
    events = ended_by_the_model_step(tmp_path, alone, LOCAL)
    assert one(events, "reply_ready").payload["run_detail"] == "no_model"
    assert ends_with_a_save(events)
    assert "model_request" not in types_of(events)


def test_a_run_with_no_model_above_up_saves_its_copy_before_its_end(
    tmp_path: Path,
) -> None:
    events = ended_by_the_model_step(tmp_path, LADDER, FRONTIER)
    assert one(events, "reply_ready").payload["run_detail"] == "model_invalid_input"
    assert ends_with_a_save(events)


class FailingBlobs(InMemoryBlobStore):
    """A blob store whose first put of a diff fails."""

    def __init__(self) -> None:
        super().__init__(64 * 1024 * 1024)
        self.failed = False

    async def put(self, data: bytes, media_type: str) -> BlobHandle | Failure:
        # Each request saves its shown text first, and a failed save of that
        # text does not stop the turn: only the diff's put is failed here.
        if media_type == DIFF_TYPE and not self.failed:
            self.failed = True
            return UNAVAILABLE
        return await super().put(data, media_type)


def test_a_save_whose_blob_fails_stops_the_turn_and_is_made_again(
    tmp_path: Path,
) -> None:
    workspace = InMemoryWorkspace(tmp_path, REPOS, {"shop": CODE_RULES})
    loop, spec = loop_in(workspace)
    assert spec.workspace is not None
    Path(spec.workspace.folder, "shop", "sale.py").write_text("RATE = 2\n")
    blobs = FailingBlobs()
    deps = dataclasses.replace(loop.deps, blobs=blobs, workspace=workspace)

    async def scenario() -> tuple[object, tuple[Event, ...], object]:
        await ask(loop)
        first = await run_turn(SESSION, spec, deps)
        before = await loop.events(SESSION)
        second = await run_turn(SESSION, spec, deps)
        return first, before, second

    first, before, second = asyncio.run(scenario())
    # No save is kept without its diff, and the run does not end unsaved.
    assert first == UNAVAILABLE
    assert "workspace_saved" not in types_of(before)
    assert isinstance(second, TurnEnd), second
    events = asyncio.run(loop.events(SESSION))
    diff = from_stored(BlobHandle, one(events, "workspace_saved").payload["diff"])
    assert b"RATE = 2" in run_blob(blobs, diff)


def run_blob(blobs: InMemoryBlobStore, handle: BlobHandle) -> bytes:
    got = asyncio.run(blobs.get(handle))
    assert isinstance(got, bytes), got
    return got


# The saved payload.


def changed(path: str) -> ChangedFile:
    return ChangedFile(path=path, status="added", added=1, removed=0, size=2)


def test_a_save_lists_200_files_in_the_order_of_their_bytes() -> None:
    paths = [f"f{n:03d}" for n in range(MOST_SAVED_FILES + 1)]
    files = tuple(changed(path) for path in reversed(["Z", "a", *paths]))
    snapshot = Snapshot("c" * 40, "t" * 40, files, 203, 0, "", False, None, ())
    payload = saved_payload(ONE, snapshot, None)
    files = payload["files"]
    assert isinstance(files, list)
    listed_paths = [file["path"] for file in files if isinstance(file, dict)]
    # Upper case comes before lower case in bytes, as git orders them.
    assert listed_paths[:3] == ["Z", "a", "f000"]
    assert len(listed_paths) == MOST_SAVED_FILES
    assert payload["files_cut"] is True
    assert payload["file_count"] == MOST_SAVED_FILES + 3


def test_a_save_orders_paths_by_their_bytes_and_not_their_code_points() -> None:
    # A path that is not UTF-8 keeps its bytes as escapes, and byte 0xff
    # comes after every byte UTF-8 begins a character with.
    not_utf8 = b"\xff.txt".decode("utf-8", "surrogateescape")
    private_use = "\ue000.txt"
    files = (changed(not_utf8), changed(private_use))
    snapshot = Snapshot("c" * 40, "t" * 40, files, 2, 0, "", False, None, ())
    listed_files = saved_payload(ONE, snapshot, None)["files"]
    assert isinstance(listed_files, list)
    paths = [file["path"] for file in listed_files if isinstance(file, dict)]
    assert paths == [private_use, not_utf8]


def test_a_save_of_200_files_lists_them_all() -> None:
    files = tuple(changed(f"f{n:03d}") for n in range(MOST_SAVED_FILES))
    snapshot = Snapshot("c" * 40, "t" * 40, files, 200, 0, "x", False, None, ())
    payload = saved_payload(ONE, snapshot, None)
    assert payload["files_cut"] is False
    assert payload["file_count"] == MOST_SAVED_FILES


def test_a_refused_save_keeps_its_problem() -> None:
    refused = Snapshot(None, None, (), 0, 0, "", False, "A link leaves the copy.", ())
    payload = saved_payload(ONE, refused, None)
    assert payload["problem"] == "A link leaves the copy."
    assert (payload["commit"], payload["failed"]) == (None, None)


@pytest.mark.parametrize("failing", range(1, 9))
def test_a_write_that_fails_anywhere_leaves_one_save_before_the_end(
    tmp_path: Path, failing: int
) -> None:
    workspace = InMemoryWorkspace(tmp_path, REPOS, {"shop": CODE_RULES})
    loop, spec = loop_in(workspace)
    log = FailingLog(loop.log, failing)
    deps = dataclasses.replace(loop.deps, log=log, workspace=workspace)

    async def scenario() -> tuple[Event, ...]:
        await ask(loop)
        for _ in range(3):
            if isinstance(await run_turn(SESSION, spec, deps), TurnEnd):
                break
        return await loop.events(SESSION)

    events = asyncio.run(scenario())
    assert types_of(events).count("workspace_saved") == 1
    assert ends_with_a_save(events)


PASSED = TestReport("exited", 0, "1 passed in 0.10s", None, 100)


def ran_in_copy(
    folder: Path, report_of: Callable[[TestJob], TestReport | None]
) -> tuple[tuple[Event, ...], InMemoryTestRunner]:
    """Run a turn in a copy whose model calls run_tests once, then is done."""
    workspace = InMemoryWorkspace(folder, REPOS, {"shop": CODE_RULES})
    handle = copy_of(workspace)
    runner = InMemoryTestRunner(report_of)
    tools = CodingTools(workspace, runner, ONE, CODE_RULES, 30_000, None)
    tests = ToolCallPart(id="t1", name="run_tests", arguments={})
    loop = in_memory(ModelByRequest(in_order(asks(tests), DONE)), tools=tools)
    spec = dataclasses.replace(in_copy(handle), tests=CODE_RULES)
    Path(handle.folder, "shop", "sale.py").write_text("RATE = 2\nCAP = 9\n")

    async def scenario() -> tuple[Event, ...]:
        await ask(loop)
        deps = dataclasses.replace(loop.deps, workspace=workspace)
        await run_turn(SESSION, spec, deps)
        return await loop.events(SESSION)

    return asyncio.run(scenario()), runner


def test_run_tests_runs_on_a_save_made_first_and_the_footer_names_its_verdict(
    tmp_path: Path,
) -> None:
    events, runner = ran_in_copy(tmp_path, lambda job: PASSED)
    kinds = types_of(events)
    # The save comes between the reply that asks for the tests and the call.
    saved_at = kinds.index("workspace_saved")
    assert kinds[saved_at - 1] == "model_response"
    assert kinds[saved_at + 1] == "tool_intent"
    tree = events[saved_at].payload["tree"]
    (job,) = runner.jobs
    assert job.commit == events[saved_at].payload["commit"]
    # The end's own save has the same tree, so the verdict is on it too.
    saved = one(events, "tool_result").payload["tests"]
    assert isinstance(saved, dict) and saved["tree"] == tree
    assert kinds.count("workspace_saved") == 2
    text = one(events, "reply_ready").payload["text"]
    assert isinstance(text, str)
    line = f"[Workspace {ONE}: 1 file, +2 -0. Tests: pass on this snapshot.]"
    assert text.endswith(f"\n{line}")


def test_a_change_after_the_tests_leaves_the_end_s_save_untested(
    tmp_path: Path,
) -> None:
    def changed_after(job: TestJob) -> TestReport:
        # Stands in for a change the agent makes after the tests ran.
        Path(tmp_path, "copies", ONE, "shop", "sale.py").write_text("RATE = 3\n")
        return PASSED

    events, _ = ran_in_copy(tmp_path, changed_after)
    trees = [
        event.payload["tree"] for event in events if event.type == "workspace_saved"
    ]
    assert len(trees) == 2 and trees[0] != trees[1]
    text = one(events, "reply_ready").payload["text"]
    assert isinstance(text, str)
    assert text.endswith("Tests: not run on this snapshot.]")


def test_a_run_the_model_step_ends_names_the_tests_on_its_save(
    tmp_path: Path,
) -> None:
    workspace = InMemoryWorkspace(tmp_path, REPOS, {"shop": CODE_RULES})
    handle = copy_of(workspace)
    tools = CodingTools(
        workspace, InMemoryTestRunner(lambda job: PASSED), ONE, CODE_RULES, 30_000, None
    )
    tests = ToolCallPart(id="t1", name="run_tests", arguments={})
    broken = Failure(kind="invalid_input", effect="none", message="Bad.", source="m")
    local = ModelByRequest(in_order(asks(tests), ScriptedBreak((), broken)))
    loop = in_memory(local, tools=tools)
    spec = dataclasses.replace(
        LADDER, workspace=handle, work_dir=handle.folder, tests=CODE_RULES
    )
    Path(handle.folder, "shop", "sale.py").write_text("RATE = 2\n")

    async def scenario() -> tuple[Event, ...]:
        await ask(loop)
        deps = dataclasses.replace(
            loop.deps,
            models={LOCAL: local, FRONTIER: ModelByRequest(in_order(DONE))},
            health={FRONTIER: SteeredHealth(DOWN)},
            workspace=workspace,
        )
        await run_turn(SESSION, spec, deps)
        return await loop.events(SESSION)

    events = asyncio.run(scenario())
    ready = one(events, "reply_ready").payload
    assert ready["run_detail"] == "model_invalid_input"
    text = ready["text"]
    assert isinstance(text, str)
    assert text.endswith("Tests: pass on this snapshot.]")
