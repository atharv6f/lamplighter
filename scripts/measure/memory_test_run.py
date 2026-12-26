"""Measures one memory test, started and read through the running service's link.

    uv run python -m scripts.measure.memory_test_run

The service runs on folders of its own, with the day's cap at $2, so the
test stops once it has spent that. The test asks each of the made-up
probe set's 40 questions twice, without memory and then with it, on the
model of the repo's settings: 80 model calls. The local model's server
must be up, since the test asks it before it starts.

The service offers every built capability (`own_service_built`): the
memory test's capability waits on the sessions' to be listed, and this
measures the test, not the list.

Rule: the operation ends done; `memory.test_last` gives a result of the
set's questions, from made-up facts, with more right with memory than
without; and the spend the test noted in the service's own session counts
one run for each question asked twice, for no more than the cap.
"""

import asyncio
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path

from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.core.event_types import SPEND_NOTED
from lamplighter.ports import Event, service_session_id
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import LinkHelloReturns
from scripts.measure.coding_chat import ready
from scripts.measure.own_service import stop_service
from scripts.measure.own_service_built import start_built_service
from scripts.measure.own_settings import Own, own_settings, replaced_once
from scripts.measure.owner_link_numbers import HELLO
from scripts.measure.store_reading import read_session
from scripts.measure.verdict import judged

CAP_DOLLARS = 2.0
QUESTIONS = 40
# Eighty calls, each well under a minute even on the local model.
TEST_S = 80 * 60.0
_BETWEEN_S = 10.0
ENDED = ("done", "failed", "cancelled")


def capped_settings_at(root: Path, dollars: float) -> Own:
    """Write the measurement's settings, with the day's cap at `dollars`."""
    own = own_settings(root)
    text = own.settings.read_text()
    capped = replaced_once(
        text, "\ndaily_dollars = 3.0\n", f"\ndaily_dollars = {dollars}\n"
    )
    own.settings.write_text(capped)
    return own


async def linked(own: Own) -> OwnerSocketClient:
    """Connect to the measurement's service and say hello, as the app does."""
    link = OwnerSocketClient(own.store / SOCKET_FILE)
    hello = await link.hello(HELLO)
    if not isinstance(hello, LinkHelloReturns):
        await link.close()
        raise SystemExit(f"The service gave no hello: {hello}")
    return link


async def _read(link: OwnerSocketClient, call: str, params: JsonObject) -> JsonObject:
    answer = await link.read(call, params)
    if isinstance(answer, Refusal):
        raise SystemExit(f"{call} was refused: {answer}")
    return answer


async def _act(link: OwnerSocketClient, call: str, params: JsonObject) -> JsonObject:
    answer = await link.act(call, params)
    if isinstance(answer, Refusal):
        raise SystemExit(f"{call} was refused: {answer}")
    return answer


async def _tested(own: Own) -> tuple[str, JsonObject | None]:
    # Starts the test, waits for its operation to end, and gives its state
    # and the last result the service then gives.
    link = await linked(own)
    try:
        started = await _act(link, "memory.test", {"request_id": "measure-test"})
        operation = started["operation"]
        assert isinstance(operation, dict)
        state = await _ended(link, str(operation["id"]))
        last = await _read(link, "memory.test_last", {})
    finally:
        await link.close()
    result = last["last"]
    return state, result if isinstance(result, dict) else None


async def _ended(link: OwnerSocketClient, operation_id: str) -> str:
    deadline = time.monotonic() + TEST_S
    while time.monotonic() < deadline:
        got = await _read(link, "operation.get", {"operation": operation_id})
        operation = got["operation"]
        assert isinstance(operation, dict)
        state = str(operation["state"])
        done, of = operation.get("done"), operation.get("of")
        # Flushed, so a log written to a file shows the test moving.
        print(f"The test is {state}: {done} of {of}", flush=True)
        if state in ENDED:
            return state
        await asyncio.sleep(_BETWEEN_S)
    raise SystemExit(f"The test did not end in {TEST_S:.0f} seconds.")


def noted_spend(events: Sequence[Event]) -> tuple[int, int, int]:
    """Give the runs, the priced micro-dollars, and the notes with no price."""
    runs = dollars = unpriced = 0
    for event in events:
        if event.type != SPEND_NOTED:
            continue
        counted = event.payload["runs"]
        assert isinstance(counted, int)
        runs += counted
        spent = event.payload["micro_dollars"]
        if isinstance(spent, int):
            dollars += spent
        else:
            unpriced += 1
    return runs, dollars, unpriced


def judged_test(
    state: str, result: JsonObject | None, spend: tuple[int, int, int]
) -> tuple[str, bool]:
    """Say what the test gave and noted, and whether it holds to the rule."""
    runs, micro_dollars, unpriced = spend
    saw = (
        f"operation {state}; result {result}; noted {runs} runs,"
        f" ${micro_dollars / 1e6:.4f} priced, {unpriced} notes with no price"
    )
    held = (
        state == "done"
        and result is not None
        and result["questions"] == QUESTIONS
        and result["from_own_facts"] is False
        and _int(result["right_with"]) > _int(result["right_without"])
        and runs == 2 * QUESTIONS
        and micro_dollars <= CAP_DOLLARS * 1e6
    )
    return saw, held


def _int(value: object) -> int:
    assert isinstance(value, int)
    return value


def measured(own: Own) -> tuple[str, JsonObject | None]:
    """Run the service and one test, and give the operation's end and the result."""
    child = start_built_service(own)
    try:
        ready(own, child)
        return asyncio.run(_tested(own))
    finally:
        print(f"The service stopped with {stop_service(child)}.")


def main() -> int:
    """Measure one memory test, and judge its result and what it noted."""
    with tempfile.TemporaryDirectory(prefix="memory-test-") as folder:
        own = capped_settings_at(Path(folder), CAP_DOLLARS)
        state, result = measured(own)
        spend = noted_spend(read_session(own.store, service_session_id()))
    saw, held = judged_test(state, result, spend)
    rule = (
        f"the operation ends done; {QUESTIONS} made-up questions, more right"
        f" with memory than without; {2 * QUESTIONS} runs noted, at most"
        f" ${CAP_DOLLARS:.2f}"
    )
    return judged("One memory test through the link", saw, rule, held)


if __name__ == "__main__":
    raise SystemExit(main())
