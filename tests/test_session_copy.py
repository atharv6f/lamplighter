"""The copy each run of a coding session works in."""

import asyncio
import dataclasses
from pathlib import Path

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.adapters.in_memory import InMemoryWorkspace
from lamplighter.core import TurnEnd, run_turn
from lamplighter.core.coding_spec import CodingLimits, coding_spec
from lamplighter.core.session_copy import (
    Busy,
    PrepareReview,
    asked_workspace,
    kept_handle,
    review_stopped,
    session_copy,
)
from lamplighter.ports import (
    MOST_LOCKED,
    Event,
    Failure,
    FrozenPath,
    Inbound,
    InboxEntry,
    PullAsk,
    TextPart,
    Usage,
    WorkspaceAsk,
    WorkspaceHandle,
    from_stored,
    saved_size,
    to_plain,
)
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC, inbound, row, stop
from tests.workspace_kit import CODE_RULES, NOW, REPOS, code_request, made, run

ONE = "w" + "1" * 16
ASK = WorkspaceAsk(ONE, code_request())
OTHER = "sess-b"
USAGE = Usage(input_uncached=100, cache_read=0, cache_write=0, output=20)
LIMITS = CodingLimits(
    max_steps=20, max_seconds=600, max_tokens=100_000, max_micro_dollars=500_000
)


def workspace_on(tmp_path: Path) -> InMemoryWorkspace:
    rules = {"shop": CODE_RULES}
    return InMemoryWorkspace(tmp_path / "workspaces", REPOS, rules)


def coding_row(native_id: str, ask: WorkspaceAsk | None = ASK) -> Inbound:
    return dataclasses.replace(inbound(native_id, "Add a discount."), workspace=ask)


def copy_of(
    workspace: InMemoryWorkspace,
    events: tuple[Event, ...] = (),
    rows: tuple[InboxEntry, ...] = (),
    holders: dict[str, str] | None = None,
) -> object:
    return run(session_copy(SESSION, events, rows, holders or {}, workspace, NOW))


def test_a_new_session_gets_the_copy_its_first_row_asks_for(tmp_path: Path) -> None:
    workspace = workspace_on(tmp_path)
    handle = copy_of(workspace, rows=(row(1, coding_row("m1")), row(2, inbound("m2"))))
    assert isinstance(handle, WorkspaceHandle)
    assert (handle.workspace_id, handle.repo) == (ONE, "shop")
    assert copy_of(workspace, rows=(row(1, coding_row("m1")),)) == handle


def test_a_pending_stop_or_press_ahead_of_the_first_message_is_passed_over(
    tmp_path: Path,
) -> None:
    workspace = workspace_on(tmp_path)
    press = dataclasses.replace(
        inbound("p1"), kind="approval_answer", approval_id="a1", answer="yes"
    )
    rows = (row(1, stop("s1")), row(2, press), row(3, coding_row("m1")))
    handle = copy_of(workspace, rows=rows)
    assert isinstance(handle, WorkspaceHandle) and handle.workspace_id == ONE


def test_a_session_with_no_ask_works_in_the_work_folder(tmp_path: Path) -> None:
    workspace = workspace_on(tmp_path)
    assert copy_of(workspace) is None
    assert copy_of(workspace, rows=(row(1, inbound("m1")),)) is None
    # Only the oldest row of a new session names its copy.
    later = (row(1, inbound("m1")), row(2, coding_row("m2")))
    assert copy_of(workspace, rows=later) is None
    listed = run(workspace.workspaces())
    assert listed == ()


def test_a_copy_another_sessions_open_run_holds_is_busy(tmp_path: Path) -> None:
    workspace = workspace_on(tmp_path)
    rows = (row(1, coding_row("m1")),)
    assert copy_of(workspace, rows=rows, holders={ONE: OTHER}) == Busy(OTHER)
    assert run(workspace.workspaces()) == ()
    own = copy_of(workspace, rows=rows, holders={ONE: SESSION})
    assert isinstance(own, WorkspaceHandle)
    other_copy = {"w" + "2" * 16: OTHER}
    assert isinstance(
        copy_of(workspace, rows=rows, holders=other_copy), WorkspaceHandle
    )


def test_a_failed_create_is_given_back(tmp_path: Path) -> None:
    workspace = workspace_on(tmp_path)
    unknown = dataclasses.replace(ASK, request=code_request(base="no-such-branch"))
    failed = copy_of(workspace, rows=(row(1, coding_row("m1", unknown)),))
    assert isinstance(failed, Failure) and failed.kind == "invalid_input"


def first_run(loop: Loop, workspace: InMemoryWorkspace) -> tuple[Event, ...]:
    """Run a coding session's first turn as the worker will, and give its log."""

    async def scenario() -> tuple[Event, ...]:
        accepted = await loop.inbox.accept(coding_row("m1"))
        assert not isinstance(accepted, Failure), accepted
        pending = await loop.inbox.pending()
        assert not isinstance(pending, Failure)
        found = await session_copy(SESSION, (), pending, {}, workspace, NOW)
        assert isinstance(found, WorkspaceHandle), found
        wall = {"system": "made-up", "work": found.folder}
        spec = coding_spec(SPEC, found, CODE_RULES, LIMITS, wall)
        spec = dataclasses.replace(spec, asked=ASK)
        assert isinstance(
            await run_turn(
                SESSION, spec, dataclasses.replace(loop.deps, workspace=workspace)
            ),
            TurnEnd,
        )
        return await loop.events(SESSION)

    return asyncio.run(scenario())


def done_loop() -> Loop:
    done = ScriptedReply((TextPart(text="Done."),), "end", USAGE)
    return in_memory(ModelByRequest(in_order(done, done, done)))


def test_the_first_run_keeps_the_copy_it_asked_for_and_its_handle(
    tmp_path: Path,
) -> None:
    workspace = workspace_on(tmp_path)
    events = first_run(done_loop(), workspace)
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    (run_started,) = [e for e in events if e.type == "run_started"]
    assert from_stored(WorkspaceAsk, run_started.payload["asked"]) == ASK
    assert run_started.payload["workspace"] == kept_handle(handle)
    plain = to_plain(handle)
    assert isinstance(plain, dict)
    assert run_started.payload["workspace"] == {
        name: value for name, value in plain.items() if name != "frozen"
    }
    assert asked_workspace(events, ()) == ASK


def test_a_later_run_names_its_copy_and_asks_for_nothing_new(
    tmp_path: Path,
) -> None:
    workspace = workspace_on(tmp_path)
    loop = done_loop()
    events = first_run(loop, workspace)
    handle = made(run(workspace.create(ONE, code_request(), NOW)))

    async def second() -> tuple[Event, ...]:
        accepted = await loop.inbox.accept(inbound("m2", "And a test for it."))
        assert not isinstance(accepted, Failure), accepted
        pending = await loop.inbox.pending()
        assert not isinstance(pending, Failure)
        found = await session_copy(SESSION, events, pending, {}, workspace, NOW)
        assert found == handle
        spec = coding_spec(SPEC, handle, CODE_RULES, LIMITS, {"system": "made-up"})
        assert isinstance(
            await run_turn(
                SESSION, spec, dataclasses.replace(loop.deps, workspace=workspace)
            ),
            TurnEnd,
        )
        return await loop.events(SESSION)

    both = asyncio.run(second())
    later = [e for e in both if e.type == "run_started"][1]
    assert "asked" not in later.payload
    assert asked_workspace(both, ()) == ASK
    assert later.payload["workspace"] == kept_handle(handle)


def test_a_stop_before_the_first_message_leaves_the_copy_asked_for(
    tmp_path: Path,
) -> None:
    workspace = workspace_on(tmp_path)
    loop = done_loop()

    async def scenario() -> tuple[Event, ...]:
        # The stop alone starts the session and starts no run.
        accepted = await loop.inbox.accept(stop("s1"))
        assert not isinstance(accepted, Failure), accepted
        await run_turn(SESSION, SPEC, loop.deps)
        accepted = await loop.inbox.accept(coding_row("m1"))
        assert not isinstance(accepted, Failure), accepted
        pending = await loop.inbox.pending()
        assert not isinstance(pending, Failure)
        events = await loop.events(SESSION)
        assert [e.type for e in events] == ["session_started"]
        found = await session_copy(SESSION, events, pending, {}, workspace, NOW)
        assert isinstance(found, WorkspaceHandle), found
        spec = coding_spec(SPEC, found, CODE_RULES, LIMITS, {"system": "made-up"})
        spec = dataclasses.replace(spec, asked=ASK)
        assert isinstance(
            await run_turn(
                SESSION, spec, dataclasses.replace(loop.deps, workspace=workspace)
            ),
            TurnEnd,
        )
        return await loop.events(SESSION)

    events = asyncio.run(scenario())
    (run_started,) = [e for e in events if e.type == "run_started"]
    assert from_stored(WorkspaceAsk, run_started.payload["asked"]) == ASK
    assert asked_workspace(events, ()) == ASK


def test_a_run_keeps_its_copy_small_however_many_paths_are_frozen(
    tmp_path: Path,
) -> None:
    workspace = workspace_on(tmp_path)
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    many = tuple(
        FrozenPath("locked", f"{handle.folder}/tests/test_case_{n:05}.py")
        for n in range(MOST_LOCKED)
    )
    kept = kept_handle(dataclasses.replace(handle, frozen=many))
    assert saved_size(kept) < 1_000


def test_a_first_message_asking_for_a_copy_waits_for_a_turn_with_one() -> None:
    loop = done_loop()

    async def scenario() -> tuple[object, int, int]:
        await loop.inbox.accept(stop("s1"))
        await loop.inbox.accept(coding_row("m1"))
        # A turn with no copy, as the chat lane's: the stop is used up, and
        # the message waits.
        ended = await run_turn(SESSION, SPEC, loop.deps)
        pending = await loop.inbox.pending()
        assert not isinstance(pending, Failure)
        events = await loop.events(SESSION)
        return ended, len(pending), sum(e.type == "run_started" for e in events)

    ended, waiting, runs = asyncio.run(scenario())
    assert not isinstance(ended, Failure)
    assert (waiting, runs) == (1, 0)


def test_a_later_message_asking_for_a_copy_with_none_in_the_spec_is_a_bug() -> None:
    loop = done_loop()

    async def scenario() -> None:
        await loop.inbox.accept(inbound("m1"))
        await run_turn(SESSION, SPEC, loop.deps)
        await loop.inbox.accept(coding_row("m2"))
        await run_turn(SESSION, SPEC, loop.deps)

    with pytest.raises(ValueError, match="needs the copy's spec"):
        asyncio.run(scenario())


def test_a_later_run_asks_again_and_gets_the_marks_the_copy_has_now(
    tmp_path: Path,
) -> None:
    workspace = workspace_on(tmp_path)
    events = first_run(done_loop(), workspace)
    assert run(workspace.mark_tainted(ONE)) is None
    # A later row of the session names no copy, and needs none.
    again = copy_of(workspace, events, rows=(row(2, inbound("m2")),))
    assert isinstance(again, WorkspaceHandle) and again.tainted is True
    assert run(workspace.discard(ONE)) is None
    gone = copy_of(workspace, events, rows=(row(2, inbound("m2")),))
    assert isinstance(gone, Failure) and gone.kind == "conflict"


def test_a_session_that_began_with_no_copy_never_gets_one(tmp_path: Path) -> None:
    workspace = workspace_on(tmp_path)
    loop = done_loop()

    async def scenario() -> tuple[Event, ...]:
        accepted = await loop.inbox.accept(inbound("m1"))
        assert not isinstance(accepted, Failure), accepted
        assert isinstance(await run_turn(SESSION, SPEC, loop.deps), TurnEnd)
        return await loop.events(SESSION)

    events = asyncio.run(scenario())
    (run_started,) = [e for e in events if e.type == "run_started"]
    assert "workspace" not in run_started.payload
    assert "asked" not in run_started.payload
    assert copy_of(workspace, events, rows=(row(2, coding_row("m2")),)) is None


UNPREPARED = WorkspaceAsk(ONE, None, PullAsk("shop", 4, "main"))
PREPARED = WorkspaceAsk(
    ONE, dataclasses.replace(code_request(), mode="review", pull=4), UNPREPARED.review
)


def test_a_review_not_yet_fetched_is_to_be_prepared(tmp_path: Path) -> None:
    workspace = workspace_on(tmp_path)
    first = row(2, coding_row("m1", UNPREPARED))
    prepare = copy_of(workspace, rows=(row(1, stop("s1")), first))
    assert prepare == PrepareReview(first)
    assert run(workspace.workspaces()) == ()


def test_a_review_s_fetched_row_names_its_copy(tmp_path: Path) -> None:
    rows = (row(1, coding_row("m1", UNPREPARED)), row(2, coding_row("m2", PREPARED)))
    assert asked_workspace((), rows) == PREPARED
    # Only a fetched row for the same copy counts.
    other = dataclasses.replace(PREPARED, workspace_id="w" + "2" * 16)
    rows = (row(1, coding_row("m1", UNPREPARED)), row(2, coding_row("m2", other)))
    assert asked_workspace((), rows) == UNPREPARED


def test_a_stop_after_a_review_s_first_message_stops_it() -> None:
    first = row(2, coding_row("m1", UNPREPARED))
    fetched = row(4, coding_row("m1#prepared", PREPARED))
    assert review_stopped((first, row(3, stop("s1")), fetched))
    # A stop before the review's first message is not one for the review.
    assert not review_stopped((row(1, stop("s1")), first, fetched))
    # Nor is a stop in a session whose first message asked for a copy.
    assert not review_stopped((row(1, coding_row("m1")), row(2, stop("s1"))))
    # Nor one with no message to start a run.
    assert not review_stopped((row(5, stop("s2")),))


def test_a_review_asked_for_with_no_request_after_a_run_is_a_bug(
    tmp_path: Path,
) -> None:
    workspace = workspace_on(tmp_path)
    # A first run that kept a review's ask with no request, which routing
    # never saves.
    events = tuple(
        dataclasses.replace(
            event, payload={**event.payload, "asked": to_plain(UNPREPARED)}
        )
        if event.type == "run_started"
        else event
        for event in first_run(done_loop(), workspace)
    )
    rows = (row(1, inbound("m2")),)
    with pytest.raises(ValueError, match="run started before"):
        copy_of(workspace, events, rows)


def test_a_copy_s_first_run_with_no_ask_on_its_spec_is_a_bug(tmp_path: Path) -> None:
    workspace = workspace_on(tmp_path)
    loop = done_loop()

    async def scenario() -> None:
        accepted = await loop.inbox.accept(coding_row("m1"))
        assert not isinstance(accepted, Failure), accepted
        handle = made(await workspace.create(ONE, code_request(), NOW))
        spec = coding_spec(SPEC, handle, CODE_RULES, LIMITS, {"system": "made-up"})
        await run_turn(
            SESSION, spec, dataclasses.replace(loop.deps, workspace=workspace)
        )

    with pytest.raises(ValueError, match="keeps the request"):
        asyncio.run(scenario())
