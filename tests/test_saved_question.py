"""A question for a call on the saved copy shows the save; its yes is bound to it."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.adapters.coding_tools import CodingTools
from lamplighter.adapters.in_memory import InMemoryTestRunner, InMemoryWorkspace
from lamplighter.core import harness_texts
from lamplighter.core.action import action_hash, save_bound_hash
from lamplighter.core.event_types import WORKSPACE_SAVED
from lamplighter.core.late_yes import LATE_AFTER
from lamplighter.core.policy import APPROVAL_MISMATCH, Rule
from lamplighter.core.run_events import in_run
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_turn import run_turn
from lamplighter.core.run_view import view_of
from lamplighter.core.save_step import saved_payload
from lamplighter.ports import (
    Event,
    Failure,
    Snapshot,
    TestJob,
    TestReport,
    ToolCallPart,
    ToolEntry,
    utc_text,
)
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, asks, typed, with_rules
from tests.run_history import SESSION
from tests.test_run_turn import ask
from tests.test_save_step import ONE, copy_of, in_copy
from tests.waiting_clock import JumpingClock
from tests.workspace_kit import CODE_RULES, REPOS

ASK_TESTS = Rule("ask_tests", "ask", tool="run_tests")
PASSED = TestReport("exited", 0, "1 passed in 0.10s", None, 100)
# A save the run did not make, with another commit and nothing changed.
OTHER = Snapshot("e" * 40, "f" * 40, (), 0, 0, "", False, None, ())


class UnsavedTools(CodingTools):
    """The coding tools with `run_tests` as a tool that does not save first."""

    def list_tools(self) -> tuple[ToolEntry, ...]:
        return tuple(
            dataclasses.replace(entry, saves_first=False)
            for entry in super().list_tools()
        )


class SeenTools(CodingTools):
    """The coding tools with `run_tests` as a call that others see, as a push is."""

    def list_tools(self) -> tuple[ToolEntry, ...]:
        return tuple(
            dataclasses.replace(entry, seen_by_others=True)
            for entry in super().list_tools()
        )


class Scene:
    """A run in a copy whose model calls `run_tests` once, which a rule asks about."""

    def __init__(self, folder: Path, kind: type[CodingTools] = CodingTools) -> None:
        self.workspace = InMemoryWorkspace(folder, REPOS, {"shop": CODE_RULES})
        handle = copy_of(self.workspace)
        self.runner = InMemoryTestRunner(self.ran)
        self.jobs: list[TestJob] = []
        tools = kind(self.workspace, self.runner, ONE, CODE_RULES, 30_000, None)
        tests = ToolCallPart(id="t1", name="run_tests", arguments={})
        model = ModelByRequest(in_order(asks(tests), DONE))
        self.loop: Loop = in_memory(model, tools=tools)
        self.spec: RunSpec = with_rules(
            ASK_TESTS, spec=dataclasses.replace(in_copy(handle), tests=CODE_RULES)
        )
        # What the run's calls would have written, with a hidden character.
        Path(handle.folder, "shop", "sale.py").write_text("RATE = 2\nCAP = 9‮\n")

    def ran(self, job: TestJob) -> TestReport:
        self.jobs.append(job)
        return PASSED

    async def turn(self) -> object:
        deps = dataclasses.replace(self.loop.deps, workspace=self.workspace)
        return await run_turn(SESSION, self.spec, deps)

    async def events(self) -> tuple[Event, ...]:
        return await self.loop.events(SESSION)

    async def yes(self, after_s: float) -> None:
        clock = self.loop.clock
        assert isinstance(clock, JumpingClock)
        clock.seconds += after_s
        accepted = await self.loop.inbox.accept(
            typed("m2", "yes", utc_text(clock.now()))
        )
        assert not isinstance(accepted, Failure), accepted


def played(scene: Scene, between: bool, after_s: float = 5) -> tuple[Event, ...]:
    """Ask, maybe save another snapshot while the question is open, then say yes."""

    async def run() -> tuple[Event, ...]:
        await ask(scene.loop)
        await scene.turn()
        if between:
            await saved_again(scene)
        await scene.yes(after_s)
        await scene.turn()
        return await scene.events()

    return asyncio.run(run())


async def saved_again(scene: Scene) -> None:
    view = view_of(await scene.events())
    assert not isinstance(view, Failure), view
    at = utc_text(scene.loop.clock.now())
    event = in_run(view, at, WORKSPACE_SAVED, saved_payload(ONE, OTHER, None))
    appended = await scene.loop.log.append(SESSION, (event,), view.last_seq)
    assert not isinstance(appended, Failure), appended


def one(events: tuple[Event, ...], kind: str) -> Event:
    (found,) = (event for event in events if event.type == kind)
    return found


def test_the_question_shows_the_save_the_call_works_on(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    events = played(scene, between=False)
    asked = one(events, "approval_asked").payload
    saved = next(event for event in events if event.type == WORKSPACE_SAVED)
    summary = asked["summary"]
    assert isinstance(summary, str)
    assert summary.splitlines()[1:] == [
        f"  target: workspace:{ONE}",
        f"  saved copy: {saved.payload['commit']}",
        "  changed: 1 path, +2 -0",
        "    shop/sale.py +2 -0",
        "  diff:",
        "    --- a/shop/sale.py",
        "    +++ b/shop/sale.py",
        "    @@ -0,0 +1,2 @@",
        "    +RATE = 2",
        "    +CAP = 9\\u202e",
    ]
    # The yes runs the call on that save.
    (job,) = scene.jobs
    assert job.commit == saved.payload["commit"]


def test_a_yes_after_another_save_runs_nothing(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    events = played(scene, between=True)
    assert scene.jobs == []
    result = one(events, "tool_result").payload
    assert result["rule_id"] == APPROVAL_MISMATCH
    assert harness_texts.CHANGED_AFTER_YES in str(result["text"])


def test_a_late_yes_to_a_call_on_the_save_runs_it(tmp_path: Path) -> None:
    # What the yes was for is that save, and no night changes it.
    scene = Scene(tmp_path, SeenTools)
    scene.spec = dataclasses.replace(scene.spec, approval_ms=72 * 60 * 60 * 1000)
    played(scene, between=False, after_s=LATE_AFTER.total_seconds())
    assert len(scene.jobs) == 1


def test_the_yes_is_bound_to_the_action_and_the_save(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    events = played(scene, between=False)
    asked = one(events, "approval_asked").payload
    commit = next(event for event in events if event.type == WORKSPACE_SAVED).payload[
        "commit"
    ]
    assert isinstance(commit, str)
    plain = action_hash("run_tests", {}, f"workspace:{ONE}")
    assert asked["action_hash"] == save_bound_hash(plain, commit)


def test_a_call_that_does_not_save_first_is_asked_about_with_no_save(
    tmp_path: Path,
) -> None:
    scene = Scene(tmp_path, UnsavedTools)
    events = played(scene, between=False)
    summary = one(events, "approval_asked").payload["summary"]
    assert (
        summary
        == "run_tests asks for your yes: a read. The rule ask_tests asks for it."
    )
