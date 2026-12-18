"""The memory test through the owner link: start one, and read the last one's result.

A test asks each question of the made-up probe set twice, each time in a
throwaway store of its own: once with no memory, then with the set's
facts in memory. It grades each reply in code, as `lamplighter memory
probe` does, and keeps only the counts. It runs as long work, and uses
the model of your settings, so it is refused once the day's cap is
reached and stops when what it spent reaches what the day has left.
Its runs are in stores thrown away with it, so after each one it saves
what that run spent in the service's own session, where the day's caps
count it as they count a chat's runs.
"""

import dataclasses
import json
import logging
import shutil
from collections.abc import Mapping
from pathlib import Path

from lamplighter.app.config import Config
from lamplighter.app.link.act_runner import ActRow, Plan, Started
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.long_work import Progress
from lamplighter.app.link.wire_memory_test import MemoryTester, MemoryTestParts
from lamplighter.app.memory_probe import Arm, ProbeRequest, ProbeResult, probe_attempt
from lamplighter.app.own_context import OwnContext
from lamplighter.app.probe_set import ProbeSet
from lamplighter.core import service_session_started
from lamplighter.core.event_types import READ_VERSION, SPEND_NOTED
from lamplighter.ports import (
    ActChange,
    Failure,
    JsonObject,
    NewEvent,
    ServiceEvents,
    utc_text,
)
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    MemoryTestLastParams,
    MemoryTestLastReturns,
    MemoryTestParams,
    MemoryTestResult,
)
from lamplighter.ports.owner_wire import read_result, to_wire

_log = logging.getLogger(__name__)
CAP_REACHED = "The day's cap is reached, so no memory test starts until tomorrow."
SPENT = "The test stopped: what it spent reached what the day's cap had left."
LOCAL_DOWN = "The model on this Mac is not answering, and your settings use it."
# Who noted the spend of a test's runs, in the service's own session.
BY = "memory.test"
# Without memory first, so a test cut short has the arm it compares to.
_ARMS: tuple[Arm, ...] = ("off", "on")
# Nothing of your own folder goes into a test's runs, so its results
# hold nothing of yours and no reply repeats your instructions.
_NOTHING_OF_YOURS = OwnContext(
    instructions=None, skills=(), refused=(), files=(), tool_descriptions=()
)


async def memory_test(
    context: LinkContext, params: MemoryTestParams, client: str
) -> Plan | Refusal | Failure:
    """Plan to start a memory test, unless the day's cap or the local model refuses."""
    del params, client
    parts = context.own.get(MemoryTestParts)
    tester = parts.tester
    if tester is None:
        # A service built without the probe's parts, as a test's may be.
        return refusal("not_offered", "This service does not offer memory.test.")
    budget = await _day_left(tester)
    if isinstance(budget, Refusal | Failure):
        return budget
    config = config_for_test(tester.config)
    if not await _model_answers(tester, config):
        return refusal("local_model_down", LOCAL_DOWN)
    test = _TestRun(tester, parts.result_file, tester.probe_set, config, budget)
    return Plan(way=Started(test.work), state="")


async def memory_test_last(
    context: LinkContext, params: MemoryTestLastParams
) -> MemoryTestLastReturns | Failure:
    """Give the last finished test's result, or none when no test has finished."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    last = read_last(context.own.get(MemoryTestParts).result_file)
    if isinstance(last, Failure):
        return last
    return MemoryTestLastReturns(last=last, at_pos=at_pos)


def config_for_test(config: Config) -> Config:
    """Give the settings a test runs with: yours, memory on, nothing of your folder."""
    memory = dataclasses.replace(config.memory, enabled=True)
    return dataclasses.replace(config, own=_NOTHING_OF_YOURS, memory=memory)


def read_last(result_file: Path) -> MemoryTestResult | None | Failure:
    """Read the last result, written whole by the test that made it.

    A file that is not a result, such as one an older version wrote in
    another shape, reads as no result, with a line in the log: the next
    test writes a whole new one. A drive that cannot read it is a fault.
    """
    try:
        text = result_file.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as error:
        return _file_failure(result_file, error.strerror or "it could not be read")
    try:
        plain = json.loads(text)
    except json.JSONDecodeError:
        return _no_result(result_file, "it is not JSON")
    last = read_result(MemoryTestResult, plain)
    if not isinstance(last, MemoryTestResult):
        return _no_result(result_file, "it is not a test's result")
    return last


def _no_result(result_file: Path, why: str) -> None:
    _log.warning("The memory test's result at %s is not read: %s.", result_file, why)


@dataclasses.dataclass(frozen=True)
class _TestRun:
    """One test: what it runs with, where its result goes, and what it may spend."""

    tester: MemoryTester
    result_file: Path
    probe_set: ProbeSet
    config: Config
    budget_micro_dollars: int

    async def work(self, progress: Progress) -> JsonValue | Refusal | Failure:
        # The throwaway stores of a test a kill cut off are removed first.
        shutil.rmtree(self.tester.scratch, ignore_errors=True)
        self.tester.scratch.mkdir(mode=0o700)
        try:
            counted = await self._both_arms(progress)
        finally:
            shutil.rmtree(self.tester.scratch)
        if not isinstance(counted, MemoryTestResult):
            return counted
        written = _write(self.result_file, counted)
        return written if isinstance(written, Failure) else to_wire(counted)

    async def _both_arms(
        self, progress: Progress
    ) -> MemoryTestResult | Refusal | Failure | None:
        questions = len(self.probe_set.probes)
        right: dict[Arm, int] = {"off": 0, "on": 0}
        tally = _Tally(of=2 * questions)
        for arm in _ARMS:
            request = self._request(arm)
            for place, probe in enumerate(self.probe_set.probes, start=1):
                if progress.cancel_asked:
                    return None
                if tally.spent >= self.budget_micro_dollars:
                    return refusal("cap_reached", SPENT)
                line = f"Memory {arm}: question {place} of {questions}."
                await progress.step(tally.done, tally.of, line)
                result = await probe_attempt(self.tester.probe, request, probe, 1)
                noted = await self._noted(result)
                if noted is not None:
                    return noted
                if isinstance(result, Failure):
                    return _cut_short(result)
                right[arm] += result.passed
                tally.add(result.micro_dollars, result.model)
        await progress.step(tally.done, tally.of, "Graded.")
        return MemoryTestResult(
            questions=questions,
            right_with=right["on"],
            right_without=right["off"],
            from_own_facts=not self.probe_set.made_up,
            model=tally.model or self.config.default_model().profile.model,
            ran_at=utc_text(self.tester.probe.clock.now()),
        )

    async def _noted(self, result: ProbeResult | Failure) -> Failure | None:
        # Each attempt is a run in a store thrown away with the test, so
        # what it spent is saved where the day's caps read it, before the
        # next attempt asks what the day has left.
        at = utc_text(self.tester.probe.clock.now())
        service = ServiceEvents(service_session_started(at), _spend_notes(result, at))
        saved = await self.tester.acts.save(None, ActChange(service=service))
        return saved if isinstance(saved, Failure) else None

    def _request(self, arm: Arm) -> ProbeRequest:
        # Each arm's attempts make their stores in a folder of its own.
        folder = self.tester.scratch / arm
        folder.mkdir(mode=0o700)
        return ProbeRequest(
            probe_set=self.probe_set,
            config=self.config,
            arm=arm,
            attempts=1,
            folder=folder,
            results=folder,
            budget_micro_dollars=self.budget_micro_dollars,
        )


@dataclasses.dataclass
class _Tally:
    """The attempts done of all a test asks, what they cost, and the model asked."""

    of: int
    done: int = 0
    spent: int = 0
    model: str | None = None

    def add(self, micro_dollars: int, model: str | None) -> None:
        self.done += 1
        self.spent += micro_dollars
        self.model = model or self.model


def _spend_notes(result: ProbeResult | Failure, at: str) -> tuple[NewEvent, ...]:
    # A failed attempt may have called the model and says nothing of what
    # it cost, so it counts as a call with no price, never as free. An
    # attempt with a reply that had no price counts as one such call too,
    # besides what its priced replies cost.
    if isinstance(result, Failure):
        return (_spend(None, 1, at),)
    if result.priced:
        return (_spend(result.micro_dollars, 1, at),)
    return (_spend(result.micro_dollars, 1, at), _spend(None, 0, at))


def _spend(micro_dollars: int | None, runs: int, at: str) -> NewEvent:
    payload: JsonObject = {"micro_dollars": micro_dollars, "runs": runs, "by": BY}
    return NewEvent(SPEND_NOTED, READ_VERSION[SPEND_NOTED], payload, at)


async def _day_left(tester: MemoryTester) -> int | Refusal | Failure:
    # What the day's cap has left, in millionths of a dollar.
    reached = await tester.caps()
    if isinstance(reached, Failure):
        return reached
    if reached.micro_dollars is not None or reached.runs is not None:
        return refusal("cap_reached", CAP_REACHED)
    used = await tester.caps.used()
    if isinstance(used, Failure):
        return used
    return tester.caps.caps[0] - used.micro_dollars


async def _model_answers(tester: MemoryTester, config: Config) -> bool:
    # Only a model on this Mac has a health check; a paid model is asked
    # and its failures end each run as they would in a chat.
    first = config.default_model()
    if first.local is None:
        return True
    models = tester.probe.models(config)
    try:
        check = models.health.get(first.name)
        return check is None or await check.health() is None
    finally:
        await models.close()


def _cut_short(failure: Failure) -> Refusal:
    # A throwaway store that fails is no fault of the service's own store,
    # so the test ends with it and the service runs on.
    return refusal("service_fault", f"The test stopped: {failure.message}")


def _write(result_file: Path, result: MemoryTestResult) -> Failure | None:
    # Through a file renamed over the last, so a read finds a whole file.
    temporary = result_file.with_suffix(".json.new")
    try:
        result_file.parent.mkdir(mode=0o700, exist_ok=True)
        temporary.write_text(json.dumps(to_wire(result)) + "\n", encoding="utf-8")
        temporary.replace(result_file)
    except OSError as error:
        return _file_failure(result_file, error.strerror or "it could not be written")
    return None


def _file_failure(result_file: Path, why: str) -> Failure:
    message = f"The memory test's result at {result_file}: {why}."
    return Failure("unavailable", "none", message, "memory_test")


READS: Mapping[str, ReadHandler] = {"memory.test_last": memory_test_last}

ACTS: Mapping[str, ActRow] = {"memory.test": ActRow(handler=memory_test)}
