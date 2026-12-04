"""A coding job's check: one save of the copy, the tests on it, and the verdict."""

import asyncio
import dataclasses
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryTestRunner, InMemoryWorkspace
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_turn import run_turn
from lamplighter.core.tests_check import SETUP_SECONDS
from lamplighter.ports import (
    CheckRef,
    Event,
    Failure,
    NewEvent,
    TestJob,
    TestReport,
    TestsOnTree,
    check_id_of_tests,
    from_stored,
    rules_hash,
)
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE
from tests.run_history import SESSION, stop
from tests.test_job_check_step import job_brief
from tests.test_run_turn import FailingLog
from tests.test_save_step import FailingBlobs, FailingWorkspace, copy_of, in_copy
from tests.workspace_kit import CODE_RULES, REPOS

PASSED = TestReport("exited", 0, "1 passed in 0.10s", None, 100)
FAILED = TestReport("exited", 1, "1 failed in 0.10s", None, 100)
TESTS_CHECK = CheckRef(check_id_of_tests("shop"), rules_hash(CODE_RULES))


class Job:
    """A coding job's run in a copy of the shop, judged by its tests."""

    def __init__(
        self,
        workspace: InMemoryWorkspace,
        answer: Callable[[TestJob], TestReport | None],
    ) -> None:
        self.workspace = workspace
        self.runner = InMemoryTestRunner(answer)
        self.loop: Loop = in_memory(ModelByRequest(in_order(*[DONE] * 3)))
        handle = copy_of(workspace)
        self.folder = Path(handle.folder)
        self.spec: RunSpec = dataclasses.replace(
            in_copy(handle), check=TESTS_CHECK, tests=CODE_RULES
        )

    def write(self, path: str, text: str) -> None:
        (self.folder / path).parent.mkdir(parents=True, exist_ok=True)
        (self.folder / path).write_text(text)

    def turn(self) -> tuple[Event, ...]:
        async def scenario() -> tuple[Event, ...]:
            await accept_brief(self.loop)
            deps = dataclasses.replace(
                self.loop.deps, workspace=self.workspace, tests=self.runner
            )
            await run_turn(SESSION, self.spec, deps)
            return await self.loop.events(SESSION)

        return asyncio.run(scenario())


async def accept_brief(loop: Loop) -> None:
    # Only a run its job's own brief starts is judged by the job's check.
    accepted = await loop.inbox.accept(job_brief())
    assert not isinstance(accepted, Failure), accepted


def shop(tmp_path: Path) -> InMemoryWorkspace:
    return InMemoryWorkspace(tmp_path, REPOS, {"shop": CODE_RULES})


def kinds(events: tuple[Event, ...]) -> list[str]:
    return [event.type for event in events]


def one(events: tuple[Event, ...], kind: str) -> Event:
    (found,) = (event for event in events if event.type == kind)
    return found


def reply_text(events: tuple[Event, ...]) -> str:
    return str(one(events, "reply_ready").payload["text"])


def test_a_job_s_check_saves_the_copy_and_judges_that_save_by_its_tests(
    tmp_path: Path,
) -> None:
    job = Job(shop(tmp_path), lambda _: PASSED)
    job.write("shop/sale.py", "def rate():\n    return 2\n")
    events = job.turn()
    # One batch: the save, then the verdict, and no save after it.
    at = kinds(events).index("workspace_saved")
    assert kinds(events)[at : at + 3] == [
        "workspace_saved",
        "check_verdict",
        "reply_ready",
    ]
    assert kinds(events).count("workspace_saved") == 1
    saved, judged = one(events, "workspace_saved"), one(events, "check_verdict")
    assert saved.seq + 1 == judged.seq
    assert (judged.payload["outcome"], judged.payload["check_id"]) == (
        "pass",
        "tests:shop",
    )
    assert judged.payload["check_hash"] == rules_hash(CODE_RULES)
    (ran,) = job.runner.jobs
    assert ran.commit == saved.payload["commit"]
    assert ran.changed == ("shop/sale.py",)
    tests = from_stored(TestsOnTree, judged.payload["tests"])
    assert (tests.tree, tests.outcome, tests.started) == (
        saved.payload["tree"],
        "pass",
        True,
    )
    assert "Tests: pass on this snapshot." in reply_text(events)


def test_failing_tests_fail_the_job_s_run(tmp_path: Path) -> None:
    job = Job(shop(tmp_path), lambda _: FAILED)
    job.write("shop/sale.py", "def rate():\n    return 3\n")
    events = job.turn()
    assert one(events, "check_verdict").payload["outcome"] == "fail"
    assert "Tests: fail on this snapshot." in reply_text(events)


def test_a_change_to_a_protected_path_fails_without_a_test_run(
    tmp_path: Path,
) -> None:
    job = Job(shop(tmp_path), lambda _: PASSED)
    job.write("tests/test_prices.py", "def test_total():\n    pass\n")
    events = job.turn()
    judged = one(events, "check_verdict")
    assert judged.payload["outcome"] == "fail"
    assert job.runner.jobs == []
    tests = from_stored(TestsOnTree, judged.payload["tests"])
    assert tests.started is False


def test_a_copy_that_cannot_be_saved_gets_an_unknown_verdict(tmp_path: Path) -> None:
    # The failed save is kept beside the verdict, so the end saves no more.
    job = Job(FailingWorkspace(tmp_path, diffs=1), lambda _: PASSED)
    events = job.turn()
    judged = one(events, "check_verdict")
    assert judged.payload["outcome"] == "unknown"
    assert judged.payload["evidence"] == [
        {
            "kind": "note",
            "ref": None,
            "text": "The copy could not be saved: The disk is gone.",
        }
    ]
    assert judged.payload["tests"] is None
    assert job.runner.jobs == []
    (saved,) = (event for event in events if event.type == "workspace_saved")
    assert saved.payload["failed"] == "The disk is gone."


def test_your_stop_while_the_tests_run_gives_an_unknown_verdict(
    tmp_path: Path,
) -> None:
    job = Job(shop(tmp_path), lambda _: None)

    def stop_then_wait(_: TestJob) -> None:
        # The tests wait for their cancel, which the stop brings.
        job.loop.deps.running.ask_stop(SESSION)

    job.runner = InMemoryTestRunner(stop_then_wait)
    job.write("shop/sale.py", "def rate():\n    return 2\n")
    events = job.turn()
    judged = one(events, "check_verdict")
    assert judged.payload["outcome"] == "unknown"
    assert judged.payload["evidence"] == [
        {"kind": "note", "ref": None, "text": "The tests were stopped."}
    ]
    assert judged.payload["tests"] is None
    assert len(job.runner.jobs) == 1
    assert kinds(events).count("workspace_saved") == 1


def test_tests_that_never_end_give_an_unknown_verdict_in_time(
    tmp_path: Path,
) -> None:
    # The clock jumps to the check's limit, as nothing else is at work.
    job = Job(shop(tmp_path), lambda _: None)
    job.write("shop/sale.py", "def rate():\n    return 2\n")
    events = job.turn()
    judged = one(events, "check_verdict")
    assert judged.payload["outcome"] == "unknown"
    seconds = CODE_RULES.seconds + SETUP_SECONDS
    assert judged.payload["evidence"] == [
        {
            "kind": "note",
            "ref": None,
            "text": f"The tests check did not end within {seconds} seconds.",
        }
    ]


def test_a_turn_cancelled_while_its_tests_run_saves_no_verdict(
    tmp_path: Path,
) -> None:
    job = Job(shop(tmp_path), lambda _: PASSED)
    turns: list[asyncio.Task[object]] = []
    answers = iter([None, PASSED])

    def cancel_the_turn(_: TestJob) -> TestReport | None:
        # The first run cancels its turn and waits for the cancel to reach
        # it; the next one passes.
        if len(job.runner.jobs) == 1:
            turns[0].cancel()
        return next(answers)

    job.runner = InMemoryTestRunner(cancel_the_turn)
    job.write("shop/sale.py", "def rate():\n    return 2\n")

    async def scenario() -> tuple[tuple[Event, ...], tuple[Event, ...]]:
        await accept_brief(job.loop)
        deps = dataclasses.replace(
            job.loop.deps, workspace=job.workspace, tests=job.runner
        )
        turns.append(asyncio.ensure_future(run_turn(SESSION, job.spec, deps)))
        with pytest.raises(asyncio.CancelledError):
            await turns[0]
        cancelled = await job.loop.events(SESSION)
        again = await run_turn(SESSION, job.spec, deps)
        assert not isinstance(again, Failure), again
        return cancelled, await job.loop.events(SESSION)

    cancelled, events = asyncio.run(scenario())
    assert "check_verdict" not in kinds(cancelled)
    assert "workspace_saved" not in kinds(cancelled)
    assert len(job.runner.jobs) == 2
    assert one(events, "check_verdict").payload["outcome"] == "pass"


class LosesTheVerdictOnce(FailingLog):
    """A log that fails the first append holding a check's verdict."""

    async def append(
        self, session_id: str, events: Sequence[NewEvent], expected_seq: int
    ) -> int | Failure:
        if self.failing and any(event.type == "check_verdict" for event in events):
            self.failing = 0
            return self.failure
        return await self.inner.append(session_id, events, expected_seq)


def test_a_check_whose_batch_is_lost_runs_the_tests_again(tmp_path: Path) -> None:
    job = Job(shop(tmp_path), lambda _: PASSED)
    job.write("shop/sale.py", "def rate():\n    return 2\n")
    log = LosesTheVerdictOnce(job.loop.log, failing=1)

    async def scenario() -> tuple[Failure | None, tuple[Event, ...]]:
        await accept_brief(job.loop)
        deps = dataclasses.replace(
            job.loop.deps, log=log, workspace=job.workspace, tests=job.runner
        )
        lost = await run_turn(SESSION, job.spec, deps)
        again = await run_turn(SESSION, job.spec, deps)
        assert not isinstance(again, Failure), again
        return (lost if isinstance(lost, Failure) else None), await job.loop.events(
            SESSION
        )

    lost, events = asyncio.run(scenario())
    assert lost == log.failure
    # Neither the save nor the verdict of the lost batch was written, so
    # the next pass saves the copy again and runs its tests again.
    assert len(job.runner.jobs) == 2
    assert kinds(events).count("workspace_saved") == 1
    assert kinds(events).count("check_verdict") == 1
    assert one(events, "check_verdict").payload["outcome"] == "pass"


class StopsAfterTheReply(FailingLog):
    """A log that saves a stop in the inbox once the model's reply is written."""

    def __init__(self, loop: Loop) -> None:
        super().__init__(loop.log, failing=0)
        self.loop = loop

    async def append(
        self, session_id: str, events: Sequence[NewEvent], expected_seq: int
    ) -> int | Failure:
        appended = await self.inner.append(session_id, events, expected_seq)
        if any(event.type == "model_response" for event in events):
            accepted = await self.loop.inbox.accept(stop("stop-1"))
            assert not isinstance(accepted, Failure), accepted
        return appended


def test_a_stop_waiting_as_the_check_begins_runs_no_tests(tmp_path: Path) -> None:
    # The stop's flag is down by the next pass, so only the waiting row
    # tells the check of it.
    job = Job(shop(tmp_path), lambda _: PASSED)
    job.write("shop/sale.py", "def rate():\n    return 2\n")
    log = StopsAfterTheReply(job.loop)

    async def scenario() -> tuple[Event, ...]:
        await accept_brief(job.loop)
        deps = dataclasses.replace(
            job.loop.deps, log=log, workspace=job.workspace, tests=job.runner
        )
        ended = await run_turn(SESSION, job.spec, deps)
        assert not isinstance(ended, Failure), ended
        return await job.loop.events(SESSION)

    events = asyncio.run(scenario())
    judged = one(events, "check_verdict")
    assert judged.payload["outcome"] == "unknown"
    assert judged.payload["evidence"] == [
        {"kind": "note", "ref": None, "text": "The tests were stopped."}
    ]
    assert job.runner.jobs == []


def test_a_diff_that_cannot_be_kept_costs_no_test_run(tmp_path: Path) -> None:
    job = Job(shop(tmp_path), lambda _: PASSED)
    job.write("shop/sale.py", "def rate():\n    return 2\n")
    blobs = FailingBlobs()

    async def scenario() -> tuple[Failure | None, tuple[Event, ...]]:
        await accept_brief(job.loop)
        deps = dataclasses.replace(
            job.loop.deps, blobs=blobs, workspace=job.workspace, tests=job.runner
        )
        lost = await run_turn(SESSION, job.spec, deps)
        again = await run_turn(SESSION, job.spec, deps)
        assert not isinstance(again, Failure), again
        return (lost if isinstance(lost, Failure) else None), await job.loop.events(
            SESSION
        )

    lost, events = asyncio.run(scenario())
    assert lost is not None
    # The failed store came before the tests, so they ran only once.
    assert len(job.runner.jobs) == 1
    assert one(events, "check_verdict").payload["outcome"] == "pass"
