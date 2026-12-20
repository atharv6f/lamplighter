"""A tour of every refusal the app can meet on an act, made on cue by the fault switch.

Each stop is one act and one reason: each reason the contract lists for that
act, and once each reason the service may give on any call, on the first act
of the contract. The tour orders the switch to refuse the act's next request
with the stop's reason, says which act to press, and waits until the press
has met the refusal, so the person or the test pressing can look at the
page and keep a picture. A reason that carries more than a refusal can hold
(the challenge of `confirmation_needed`) is left to the service's own acts.

    uv run python -m tests.owner_link.refusal_tour plan
    uv run python -m tests.owner_link.refusal_tour run /tmp/sw/faults.sock [--from 12]

`run` prints one line as each stop begins and one as it ends, `met` or
`not pressed`, and goes on to the next.
"""

import argparse
import asyncio
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.owner_rpc import line_of
from lamplighter.adapters.stream_lines import read_line
from lamplighter.ports.json_value import JsonObject, JsonValue

CONTRACT = Path(__file__).resolve().parents[2] / "contract" / "owner_link.json"
# A refusal the switch cannot make: it carries the challenge to answer.
MADE_BY_THE_SERVICE = frozenset({"confirmation_needed"})
# Long enough to find the page and press; a stop not pressed by then is
# said and passed.
PRESS_WAIT_S = 600.0
_LOOK_S = 0.5


@dataclass(frozen=True, slots=True)
class Stop:
    """One act and one reason to refuse it with."""

    call: str
    reason: str


def stops(contract: JsonObject) -> list[Stop]:
    """Give the tour's stops, in the contract's order of acts."""
    methods = contract["method"]
    reasons = contract["reason"]
    assert isinstance(methods, dict) and isinstance(reasons, dict)
    acts = [name for name, call in methods.items() if _field(call, "kind") == "act"]
    found = [
        Stop(act, str(reason))
        for act in acts
        for reason in _listed(methods[act])
        if reason not in MADE_BY_THE_SERVICE
    ]
    found += [
        Stop(acts[0], name)
        for name, reason in reasons.items()
        if _field(reason, "any_call") is True and name not in MADE_BY_THE_SERVICE
    ]
    return found


def _field(record: JsonValue, name: str) -> JsonValue:
    return record.get(name) if isinstance(record, dict) else None


def _listed(call: JsonValue) -> list[JsonValue]:
    listed = _field(call, "reasons")
    return listed if isinstance(listed, list) else []


async def _asked(control: Path, order: JsonObject) -> JsonObject:
    reader, writer = await asyncio.open_unix_connection(control)
    try:
        writer.write(line_of(order))
        await writer.drain()
        answer = json.loads(await read_line(reader))
        assert answer.get("ok") is True, answer
        return answer
    finally:
        writer.close()


async def visited(control: Path, stop: Stop, wait_s: float) -> bool:
    """Order the stop's refusal and wait for a press to meet it; say whether one did.

    A stop not pressed in time has its order taken back, so it cannot meet
    the next stop's press.
    """
    order: JsonObject = {"order": "refuse", "method": stop.call, "reason": stop.reason}
    await _asked(control, order)
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        left = (await _asked(control, {"order": "left"}))["left"]
        if left == []:
            return True
        await asyncio.sleep(_LOOK_S)
    await _asked(control, {"order": "drop"})
    return False


async def toured(control: Path, tour: list[Stop], first: int, wait_s: float) -> None:
    """Visit the stops from number `first`, counted from 1, saying each."""
    for number, stop in enumerate(tour, start=1):
        if number < first:
            continue
        print(
            f"{number}/{len(tour)}: press {stop.call}, refused {stop.reason}",
            flush=True,
        )
        met = await visited(control, stop, wait_s)
        print(f"{number}/{len(tour)}: {'met' if met else 'not pressed'}", flush=True)


def main(argv: list[str]) -> int:
    """Print the tour's plan, or run it on a switch's control socket."""
    parser = argparse.ArgumentParser(prog="refusal_tour", description=__doc__)
    steps = parser.add_subparsers(dest="step", required=True)
    steps.add_parser("plan")
    run = steps.add_parser("run")
    run.add_argument("control", type=Path, help="the fault switch's control socket")
    run.add_argument("--from", dest="first", type=int, default=1)
    args = parser.parse_args(argv)
    tour = stops(json.loads(CONTRACT.read_text(encoding="utf-8")))
    if args.step == "plan":
        for number, stop in enumerate(tour, start=1):
            print(f"{number}\t{stop.call}\t{stop.reason}")
        return 0
    asyncio.run(toured(args.control, tour, args.first, PRESS_WAIT_S))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
