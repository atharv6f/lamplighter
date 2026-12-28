"""The memory test through the link: both arms graded, its caps, its result."""

import asyncio
import dataclasses
import json
import time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from lamplighter.adapters.sqlite import SqliteActStore, SqliteEventLog
from lamplighter.app.link import LongWork, OwnParts, Plan, Progress, SignalHub, Started
from lamplighter.app.link.memory_test import (
    CAP_REACHED,
    LOCAL_DOWN,
    SPENT,
    config_for_test,
    memory_test,
    memory_test_last,
    read_last,
)
from lamplighter.app.link.wire_memory_test import MemoryTester, MemoryTestParts
from lamplighter.app.model_set import ModelSet
from lamplighter.app.probe_set import ProbeSet, load_probe_set
from lamplighter.core import DailyCaps, DayCaps, Held
from lamplighter.core.event_types import SPEND_NOTED
from lamplighter.ports import (
    Failure,
    HealthCheck,
    JsonObject,
    NewEvent,
    owner_wire,
    service_session_id,
    utc_text,
)
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    MemoryTestLastParams,
    MemoryTestLastReturns,
    MemoryTestParams,
    MemoryTestResult,
)
from tests.fake_clock import FakeClock
from tests.ladder_kit import SteeredHealth
from tests.link.memory_link import LIMIT, memory_bench
from tests.link.no_operations import NoOperations
from tests.sqlite.helpers import opened
from tests.test_memory_probe import Probing

PARAMS = MemoryTestParams(request_id="r-test")


class StepsKept(NoOperations):
    """An operation store that keeps each step of progress the work saved."""

    def __init__(self) -> None:
        self.steps: list[tuple[int | None, int | None, str | None]] = []

    async def progress(
        self, operation_id: str, done: int | None, of: int | None, line: str | None
    ) -> None | Failure:
        self.steps.append((done, of, line))
        return None


class Down:
    """The health check of a model server that does not answer."""

    async def health(self) -> Failure | None:
        return Failure("unavailable", "none", "made up: refused", "test")


@dataclasses.dataclass
class MemoryDesk:
    """A probe set seeded with made-up facts, the test's parts and its progress."""

    probing: Probing
    parts: MemoryTestParts
    steps: StepsKept
    log: SqliteEventLog

    @property
    def tester(self) -> MemoryTester:
        assert self.parts.tester is not None
        return self.parts.tester

    def start(self) -> Plan | Refusal | Failure:
        context = dataclasses.replace(
            memory_bench().context, own=OwnParts([self.parts])
        )
        return asyncio.run(memory_test(context, PARAMS, "app"))

    def run(self, cancel: bool = False) -> JsonValue | Refusal | Failure:
        """Start the test and run its work to its end, as the runner's task does."""
        plan = self.start()
        assert isinstance(plan, Plan) and isinstance(plan.way, Started), plan
        work = LongWork(self.steps, FakeClock(), SignalHub())
        progress = Progress("op-1", work)
        if cancel:
            progress.ask_cancel()
        work_of = plan.way.work

        async def carried() -> JsonValue | Refusal | Failure:
            return await work_of(progress)

        return asyncio.run(carried())

    def finished(self) -> MemoryTestResult:
        """Run the test to its end, and give the result it gave."""
        given = self.run()
        assert not isinstance(given, Refusal | Failure), given
        result = owner_wire.read_result(MemoryTestResult, given)
        assert isinstance(result, MemoryTestResult), result
        return result

    def notes(self) -> list[JsonObject]:
        """Give the spend the test noted in the service's own session, in order."""
        events = asyncio.run(self.log.read(service_session_id(), 0))
        assert not isinstance(events, Failure), events
        return [event.payload for event in events if event.type == SPEND_NOTED]

    def last(self) -> MemoryTestResult | None:
        context = dataclasses.replace(
            memory_bench().context, own=OwnParts([self.parts])
        )
        found = asyncio.run(memory_test_last(context, MemoryTestLastParams()))
        assert isinstance(found, MemoryTestLastReturns), found
        return found.last


def _loaded(set_file: Path) -> ProbeSet:
    probe_set = load_probe_set(set_file)
    assert isinstance(probe_set, ProbeSet), probe_set
    return probe_set


def desk_for(
    tmp_path: Path, dollars: float = 3.0, spent: int = 0, **changes: Any
) -> MemoryDesk:
    """Give a test whose day's cap is `dollars`, of which `spent` went already."""
    probing = Probing(tmp_path)
    probing.seeded()
    clock = FakeClock()
    connection = opened(tmp_path / "state.db")
    log = SqliteEventLog(connection, {}, LIMIT)
    if spent:
        paid = NewEvent(
            type="model_response",
            v=1,
            payload={"cost_micro_dollars": spent},
            at=utc_text(clock.now()),
            run_id="r-earlier",
        )
        assert asyncio.run(log.append("s-earlier", [paid], 0)) == 1
    caps = DailyCaps(
        log,
        clock,
        Held(DayCaps(round(dollars * 1_000_000), 100)),
        lambda: ZoneInfo("UTC"),
    )
    tester = MemoryTester(
        # The caps' clock, so what the test notes falls in the caps' day.
        probe=dataclasses.replace(probing.parts(), clock=clock),
        probe_set=_loaded(probing.set_file),
        config=probing.config,
        caps=caps,
        acts=SqliteActStore(connection, clock, LIMIT),
        scratch=tmp_path / "store" / "memory-test",
    )
    tester = dataclasses.replace(tester, **changes)
    (tmp_path / "store").mkdir()
    result_file = tmp_path / "store" / "memory" / "test_last.json"
    return MemoryDesk(probing, MemoryTestParts(result_file, tester), StepsKept(), log)


def test_a_test_asks_each_question_without_memory_then_with_it(tmp_path: Path) -> None:
    test = desk_for(tmp_path)
    result = test.finished()
    # The scripted model answers only from what it sees: without memory
    # only "I do not know" is right, and with it every question is.
    assert (result.questions, result.right_without, result.right_with) == (4, 1, 4)
    assert result.from_own_facts is False
    assert result.model == test.probing.config.default_model().profile.model
    assert [line for _, _, line in test.steps.steps] == [
        *(f"Memory off: question {n} of 4." for n in range(1, 5)),
        *(f"Memory on: question {n} of 4." for n in range(1, 5)),
        "Graded.",
    ]
    assert [(done, of) for done, of, _ in test.steps.steps] == [
        *((n, 8) for n in range(8)),
        (8, 8),
    ]


def test_the_last_result_is_read_back_and_none_before_any(tmp_path: Path) -> None:
    test = desk_for(tmp_path)
    assert test.last() is None
    result = test.finished()
    assert test.last() == result
    saved = json.loads(test.parts.result_file.read_text())
    assert set(saved) == {
        "questions",
        "right_with",
        "right_without",
        "from_own_facts",
        "model",
        "ran_at",
    }


def test_the_throwaway_stores_are_removed_with_any_a_kill_left(tmp_path: Path) -> None:
    test = desk_for(tmp_path)
    left = test.tester.scratch / "off" / "sister-1"
    left.mkdir(parents=True)
    test.run()
    assert not test.tester.scratch.exists()


def test_a_test_is_refused_once_the_days_cap_is_reached(tmp_path: Path) -> None:
    refused = desk_for(tmp_path, dollars=0.0).start()
    assert isinstance(refused, Refusal)
    assert (refused.reason, refused.message.text) == ("cap_reached", CAP_REACHED)


def test_a_test_stops_when_it_has_spent_what_the_day_had_left(tmp_path: Path) -> None:
    # A millionth of a dollar left: the first answer spends more than that.
    test = desk_for(tmp_path, dollars=0.000_001)
    ended = test.run()
    assert isinstance(ended, Refusal)
    assert (ended.reason, ended.message.text) == ("cap_reached", SPENT)
    assert len(test.steps.steps) == 1
    assert not test.parts.result_file.exists()


def test_what_the_day_spent_already_is_not_spent_again(tmp_path: Path) -> None:
    # A dollar a day, all of it but a millionth spent before the test.
    test = desk_for(tmp_path, dollars=1.0, spent=999_999)
    ended = test.run()
    assert isinstance(ended, Refusal) and ended.message.text == SPENT
    assert len(test.steps.steps) == 1


def test_a_cancelled_test_keeps_no_result(tmp_path: Path) -> None:
    test = desk_for(tmp_path)
    assert test.run(cancel=True) is None
    assert test.steps.steps == []
    assert not test.parts.result_file.exists()
    assert not test.tester.scratch.exists()


@pytest.mark.parametrize("silent", [Down(), SteeredHealth(hang=True)])
def test_a_test_on_a_local_model_that_does_not_answer_is_refused(
    tmp_path: Path, silent: HealthCheck
) -> None:
    test = desk_for(tmp_path)
    config = test.probing.config
    routes = (
        *config.routes[:-1],
        dataclasses.replace(config.routes[-1], models=("local",)),
    )
    probe = test.tester.probe

    async def close() -> None:
        pass

    def models(settings: object) -> ModelSet:
        del settings
        return ModelSet({}, {"local": silent}, close)

    test = dataclasses.replace(
        test,
        parts=MemoryTestParts(
            test.parts.result_file,
            dataclasses.replace(
                test.tester,
                config=dataclasses.replace(config, routes=routes),
                probe=dataclasses.replace(probe, models=models),
            ),
        ),
    )
    began = time.monotonic()
    refused = test.start()
    assert isinstance(refused, Refusal)
    assert (refused.reason, refused.message.text) == ("local_model_down", LOCAL_DOWN)
    # Your other acts, a stop among them, wait while this one is planned.
    assert time.monotonic() - began < 3.0


def test_a_throwaway_store_that_fails_ends_the_test_not_the_service(
    tmp_path: Path,
) -> None:
    test = desk_for(tmp_path)

    def no_store(folder: Path, config: object) -> Failure:
        del folder, config
        return Failure("unavailable", "none", "made up: the disk is full", "test")

    probe = dataclasses.replace(test.tester.probe, open_store=no_store)
    test = dataclasses.replace(
        test,
        parts=MemoryTestParts(
            test.parts.result_file, dataclasses.replace(test.tester, probe=probe)
        ),
    )
    ended = test.run()
    assert isinstance(ended, Refusal)
    assert ended.reason == "service_fault"
    assert ended.message.text == "The test stopped: made up: the disk is full"
    assert not test.tester.scratch.exists()


def test_a_service_with_no_probe_does_not_offer_the_test(tmp_path: Path) -> None:
    test = desk_for(tmp_path)
    test = dataclasses.replace(
        test, parts=MemoryTestParts(test.parts.result_file, None)
    )
    refused = test.start()
    assert isinstance(refused, Refusal) and refused.reason == "not_offered"


def test_a_tests_settings_hold_nothing_of_your_folder_and_memory_is_on(
    tmp_path: Path,
) -> None:
    config = Probing(tmp_path).config
    yours = dataclasses.replace(config.own, instructions="Made-up: call me Sam.")
    off = dataclasses.replace(
        config, own=yours, memory=dataclasses.replace(config.memory, enabled=False)
    )
    used = config_for_test(off)
    assert used.memory.enabled
    assert (used.own.instructions, used.own.skills, used.own.files) == (None, (), ())
    assert used.routes == config.routes


def test_a_last_result_in_another_shape_reads_as_none(tmp_path: Path) -> None:
    broken = tmp_path / "test_last.json"
    broken.write_text("not json")
    assert read_last(broken) is None
    broken.write_text(json.dumps({"questions": 4}))
    assert read_last(broken) is None


def test_a_last_result_the_drive_cannot_read_is_a_failure(tmp_path: Path) -> None:
    # A folder where the file should be: reading it fails as a drive does.
    (tmp_path / "test_last.json").mkdir()
    assert isinstance(read_last(tmp_path / "test_last.json"), Failure)


def test_each_run_notes_what_it_spent_where_the_day_counts_it(tmp_path: Path) -> None:
    test = desk_for(tmp_path)
    test.finished()
    notes = test.notes()
    questions = len(test.tester.probe_set.probes)
    # Each question is asked twice, once without memory and once with it.
    assert len(notes) == 2 * questions
    assert all(note["runs"] == 1 and note["by"] == "memory.test" for note in notes)
    assert all(type(note["micro_dollars"]) is int for note in notes)
    used = asyncio.run(test.tester.caps.used())
    assert not isinstance(used, Failure)
    assert used.runs == 2 * questions
    assert used.micro_dollars == sum(int(str(n["micro_dollars"])) for n in notes) > 0
    assert used.unpriced == 0


def test_a_run_with_a_reply_of_no_price_counts_a_call_with_no_price(
    tmp_path: Path,
) -> None:
    test = desk_for(tmp_path)
    config = test.tester.config
    no_price = tuple(dataclasses.replace(m, prices=None) for m in config.models)
    unpriced = dataclasses.replace(config, models=no_price)
    test.parts = MemoryTestParts(
        test.parts.result_file, dataclasses.replace(test.tester, config=unpriced)
    )
    test.finished()
    notes = test.notes()
    questions = len(test.tester.probe_set.probes)
    # One note for each run, and one with no price beside it.
    assert [n["runs"] for n in notes] == [1, 0] * 2 * questions
    assert [n["micro_dollars"] for n in notes[1::2]] == [None] * 2 * questions
    used = asyncio.run(test.tester.caps.used())
    assert not isinstance(used, Failure)
    assert (used.runs, used.unpriced) == (2 * questions, 2 * questions)


def test_a_failed_run_counts_as_a_run_with_no_price(tmp_path: Path) -> None:
    test = desk_for(tmp_path)

    def no_store(folder: Path, config: object) -> Failure:
        del folder, config
        return Failure("unavailable", "none", "made up: the disk is full", "test")

    probe = dataclasses.replace(test.tester.probe, open_store=no_store)
    test.parts = MemoryTestParts(
        test.parts.result_file, dataclasses.replace(test.tester, probe=probe)
    )
    assert isinstance(test.run(), Refusal)
    assert test.notes() == [{"micro_dollars": None, "runs": 1, "by": "memory.test"}]


class NoSave:
    """An act store whose every save fails, as a full drive would make it."""

    async def save(self, act: object, change: object) -> Failure:
        del act, change
        return Failure("unavailable", "unknown", "made up: the disk is full", "test")


def test_a_spend_that_cannot_be_noted_ends_the_test(tmp_path: Path) -> None:
    test = desk_for(tmp_path, acts=NoSave())
    ended = test.run()
    assert isinstance(ended, Failure)
    assert ended.message == "made up: the disk is full"
    # No second run started once the first's spend went unsaved.
    assert len(test.steps.steps) == 1
    assert not test.parts.result_file.exists()
