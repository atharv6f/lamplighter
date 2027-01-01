"""The checks over the owner link: one check, and a try on its planted cases."""

import asyncio
import shutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from lamplighter.adapters import CountingIds
from lamplighter.adapters.in_memory import InMemoryJobLedger, InMemoryRolloutLedger
from lamplighter.app.link import JobsParts
from lamplighter.app.link.checks import NO_CHECK, WAITING, check_read
from lamplighter.app.link.checks_parts import CheckRunning, ChecksParts, CheckTrying
from lamplighter.app.worker_lanes import WorkerLanes
from lamplighter.ports import Failure, OperationRow
from lamplighter.ports.owner_records import (
    CheckGetParams,
    CheckGetReturns,
    CheckTryParams,
    OperationCancelParams,
)
from scripts.made_up_jobs import jobs_in
from tests.fake_clock import FakeClock
from tests.link.act_kit import Linked, linked, refused
from tests.no_changes import NoChanges
from tests.planted_kit import CASES, NAME, TOTAL, Planting, planting
from tests.saved_jobs_kit import store_of
from tests.schedule_kit import NO_REPOS
from tests.watch_kit import NoFindings

JOBS = jobs_in(
    'zone = "UTC"\n[[jobs]]\nid = "sums"\ntimes = ["07:30"]\n'
    f'brief = "Add up the made-up rows."\ncheck = "{NAME}"\n'
    '[[jobs]]\nid = "notes"\ntimes = ["08:00"]\nbrief = "Note the day."\n'
)
# Real scripts run for each case, so a try's end is waited for in time.
WAIT_S = 30.0


class GatedLanes:
    """Lanes whose turn going on ends only when the test opens the gate."""

    def __init__(self) -> None:
        self.gate = asyncio.Event()

    async def between_turns[T](self, work: Callable[[], Awaitable[T]]) -> T:
        await self.gate.wait()
        return await work()


@dataclass
class Checked:
    """A check with its planted cases, and a link that reads and tries it."""

    plant: Planting
    link: Linked

    async def get(self, name: str = NAME) -> object:
        return await check_read(self.link.context, CheckGetParams(check=name))

    async def start(self, name: str = NAME, request: str = "r-1") -> str:
        params = CheckTryParams(check=name, request_id=request)
        found = await self.link.runner.run("check.try", params, "Made-up Mac app")
        assert isinstance(found, dict), found
        return cast(dict[str, Any], found["operation"])["id"]

    async def ended(self, operation_id: str) -> OperationRow:
        store = self.link.context.operations
        for _ in range(int(WAIT_S / 0.01)):
            if operation_id not in store.running():
                row = await store.store.get(operation_id)
                assert isinstance(row, OperationRow), row
                return row
            await asyncio.sleep(0.01)
        raise AssertionError(f"{operation_id} never ended")


def checked(tmp_path: Path, lanes: GatedLanes | None = None) -> Checked:
    plant = planting(tmp_path)
    plant.put()
    plant.plant_cases()
    parts = plant.parts
    jobs = JobsParts(
        ledger=InMemoryJobLedger(),
        saved=store_of(*JOBS),
        folder=parts.store_dir,
        repos=NO_REPOS,
        rollout=InMemoryRolloutLedger(),
        changes=NoChanges(),
        findings=NoFindings(),
    )
    trying = CheckTrying(
        CheckRunning(plant.check_of, parts.scratch_dir),
        CountingIds("try"),
        "made-up-revision",
        lambda: cast(WorkerLanes, lanes),
    )
    link = linked(
        tmp_path / "link",
        FakeClock(),
        ChecksParts(parts.checks_dir, parts.ledger),
        trying,
        jobs,
    )
    return Checked(plant, link)


def scene(test: Callable[[], Awaitable[None]]) -> None:
    asyncio.run(asyncio.wait_for(test(), WAIT_S * 2))


def test_a_check_never_tried_is_worth_less_and_names_its_jobs(tmp_path: Path) -> None:
    made = checked(tmp_path)

    async def test() -> None:
        found = await made.get()
        assert isinstance(found, CheckGetReturns), found
        check = found.check
        assert (check.id, check.text.text, check.text.source) == (
            NAME,
            TOTAL.decode(),
            "outside",
        )
        assert (check.strength, check.measured, check.planted) == (
            "necessary_only",
            "none",
            (),
        )
        assert check.jobs == ("sums",)

    scene(test)


def test_a_try_keeps_what_each_case_caught_and_the_check_verifies(
    tmp_path: Path,
) -> None:
    made = checked(tmp_path)

    async def test() -> None:
        row = await made.ended(await made.start())
        assert row.state == "done", row
        found = await made.get()
        assert isinstance(found, CheckGetReturns)
        check = found.check
        assert (check.strength, check.measured) == ("verifies", "clean")
        assert sorted(
            (case.name, case.wrong, case.caught) for case in check.planted
        ) == (
            sorted(
                (name, expect == "wrong", True) for name, (expect, _) in CASES.items()
            )
        )
        # The work's result is the check as it is after the try.
        assert isinstance(row.result, dict) and row.result["measured"] == "clean"
        (ledger_row,) = made.plant.ledger_rows()
        assert ledger_row["code_revision"] == "made-up-revision"

    scene(test)


def test_a_missed_case_is_shown_and_the_check_verifies_nothing(tmp_path: Path) -> None:
    made = checked(tmp_path)
    total = made.plant.checks / f"{NAME}.planted" / "right-again" / "work" / "total.txt"
    total.write_text("9\n")

    async def test() -> None:
        row = await made.ended(await made.start())
        assert row.state == "done", row
        found = await made.get()
        assert isinstance(found, CheckGetReturns)
        check = found.check
        assert (check.strength, check.measured) == (
            "necessary_only",
            "too_strict",
        )
        assert [case.name for case in check.planted if not case.caught] == [
            "right-again"
        ]

    scene(test)


def test_a_check_changed_since_its_try_shows_no_cases(tmp_path: Path) -> None:
    made = checked(tmp_path)

    async def test() -> None:
        await made.ended(await made.start())
        made.plant.put(TOTAL + b"# changed\n")
        found = await made.get()
        assert isinstance(found, CheckGetReturns)
        assert (found.check.measured, found.check.planted) == ("none", ())

    scene(test)


def test_a_check_with_too_few_cases_ends_the_try_failed(tmp_path: Path) -> None:
    made = checked(tmp_path)
    for case in ("off-by-one", "empty"):
        shutil.rmtree(made.plant.checks / f"{NAME}.planted" / case)

    async def test() -> None:
        row = await made.ended(await made.start())
        assert row.state == "failed" and row.failure is not None, row
        assert row.failure.detail == {"reason": "bad_request"}
        assert row.failure.message == (
            "A check needs at least 5 wrong cases and 2 right ones."
            f" {NAME} has 3 and 2."
        )
        assert not (made.plant.root / "bench" / "ledger.jsonl").exists()

    scene(test)


def test_a_check_that_is_not_there_is_no_such(tmp_path: Path) -> None:
    made = checked(tmp_path)

    async def test() -> None:
        # A name that is not a check's never reaches a file, even one there.
        for name in ("not-there", "Not A Name", f"../checks/{NAME}"):
            found = refused(await made.get(name), "no_such")
            assert found.message.text == NO_CHECK
            params = CheckTryParams(check=name, request_id=f"r-{len(name)}")
            started = await made.link.runner.run("check.try", params, "app")
            refused(started, "no_such")

    scene(test)


def test_a_try_waits_for_the_chats_and_says_so(tmp_path: Path) -> None:
    lanes = GatedLanes()
    made = checked(tmp_path, lanes)

    async def test() -> None:
        operation_id = await made.start()
        for _ in range(50):
            await asyncio.sleep(0)
        row = await made.link.context.operations.store.get(operation_id)
        assert isinstance(row, OperationRow)
        assert (row.state, row.line) == ("running", WAITING)
        assert not (made.plant.root / "bench" / "ledger.jsonl").exists()
        lanes.gate.set()
        assert (await made.ended(operation_id)).state == "done"

    scene(test)


def test_a_try_cancelled_while_it_waits_keeps_nothing(tmp_path: Path) -> None:
    lanes = GatedLanes()
    made = checked(tmp_path, lanes)

    async def test() -> None:
        operation_id = await made.start()
        cancel = OperationCancelParams(operation=operation_id, request_id="r-2")
        found = await made.link.runner.run("operation.cancel", cancel, "app")
        assert not isinstance(found, Failure), found
        lanes.gate.set()
        row = await made.ended(operation_id)
        assert row.state == "cancelled", row
        assert not (made.plant.root / "bench" / "ledger.jsonl").exists()

    scene(test)


def test_a_check_that_cannot_be_read_says_why(tmp_path: Path) -> None:
    made = checked(tmp_path)
    made.plant.put(b"\xff not utf-8\n")

    async def test() -> None:
        found = refused(await made.get(), "no_such")
        assert found.message.text != NO_CHECK
        assert NAME in found.message.text

    scene(test)


def test_the_cases_shown_are_those_of_the_newest_try(tmp_path: Path) -> None:
    made = checked(tmp_path)
    total = made.plant.checks / f"{NAME}.planted" / "right-again" / "work" / "total.txt"

    async def test() -> None:
        await made.ended(await made.start())
        total.write_text("9\n")
        await made.ended(await made.start(request="r-2"))
        found = await made.get()
        assert isinstance(found, CheckGetReturns)
        assert [case.name for case in found.check.planted if not case.caught] == [
            "right-again"
        ]
        assert len(made.plant.ledger_rows()) == 2

    scene(test)
