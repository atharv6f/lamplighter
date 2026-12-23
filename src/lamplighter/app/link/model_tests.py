"""The tests of the models on this Mac: what they showed, one started, one stopped.

A test puts nothing in use and changes no settings.

Expected failures, and what each becomes:
- a service that tests nothing, as the reader: `not_ready`;
- a model that is gone or that no chat can use: `no_such`;
- a test to stop that neither waits nor runs: `no_such`.
"""

import hashlib
from collections.abc import Mapping
from pathlib import Path

from lamplighter.adapters.model_files import parts_of
from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.wire_model_tests import ModelTesting
from lamplighter.ports import Failure, canonical_json
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CollectionName,
    LocalModelTest,
    ModelAssignFromAppParams,
    ModelStopTestParams,
    ModelStopTestReturns,
    ModelTestParams,
    ModelTestReturns,
    ModelTestsParams,
    ModelTestsReturns,
)
from lamplighter.ports.owner_wire import to_wire


async def model_tests(
    context: LinkContext, params: ModelTestsParams
) -> ModelTestsReturns | Failure:
    """Give the test of each model that has one."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    tests = _tests(context)
    return ModelTestsReturns(tests=tests, rev=_mark(tests), at_pos=at_pos)


async def model_test(
    context: LinkContext, params: ModelTestParams, client: str
) -> Plan | Refusal:
    """Plan a test, which then runs by itself when no chat does."""
    del client
    testing = context.own.find(ModelTesting)
    if testing is None:
        return _nothing_tests()
    if await testing.settings_for(params.app, params.name) is None:
        return refusal("no_such", "No model of that name can be used here.")

    async def write() -> ModelTestReturns:
        testing.tests.begin(params.app, params.name)
        return ModelTestReturns(at_pos=0)

    return Plan(Written(write), state=params.name)


async def model_stop_test(
    context: LinkContext, params: ModelStopTestParams, client: str
) -> Plan | Refusal:
    """Plan the end of a test that waits or runs."""
    del client
    testing = context.own.find(ModelTesting)
    if testing is None:
        return _nothing_tests()

    async def write() -> ModelStopTestReturns | Refusal:
        if not testing.tests.stop(params.app, params.name):
            return refusal("no_such", "That model is not being tested.")
        return ModelStopTestReturns(at_pos=0)

    return Plan(Written(write), state=params.name)


async def chosen_is_tested(
    context: LinkContext, params: ModelAssignFromAppParams, answer: JsonObject
) -> JsonObject:
    """Let a model that was just chosen be tested, unless it has been before."""
    testing = context.own.find(ModelTesting)
    if testing is None or "refusal" in answer:
        return answer
    # One still on its way here is tested once it arrives.
    if await testing.settings_for(params.app, params.name) is not None:
        testing.tests.begin_first(params.app, params.name)
    return answer


def arrived_is_tested(testing: ModelTesting, name: str) -> None:
    """Let a downloaded model be tested, unless the Mac has no memory left for it.

    One left out is tested when it is first chosen.
    """
    size = sum(part.stat().st_size for part in parts_of(Path(name)))
    if testing.has_room(size):
        testing.tests.begin_first("lamplighter", name)


def _tests(context: LinkContext) -> tuple[LocalModelTest, ...]:
    testing = context.own.find(ModelTesting)
    return () if testing is None else testing.tests.all()


def _mark(tests: tuple[LocalModelTest, ...]) -> str:
    wire = [to_wire(test) for test in tests]
    return hashlib.sha256(canonical_json(wire).encode("utf-8")).hexdigest()


async def _tests_rev(context: LinkContext) -> str:
    return _mark(_tests(context))


def _nothing_tests() -> Refusal:
    return refusal("not_ready", "This service does not test models.")


READS: Mapping[str, ReadHandler] = {"model.tests": model_tests}

ACTS: Mapping[str, ActRow] = {
    "model.test": ActRow(handler=model_test),
    "model.stop_test": ActRow(handler=model_stop_test),
}

MARKS: Mapping[CollectionName, MarkOf] = {"model_tests": _tests_rev}
