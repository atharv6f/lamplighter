"""Measures one comparison of a model on this Mac, asked for through the service's link.

    uv run python -m scripts.measure.model_compare_run TABLE
    uv run python -m scripts.measure.model_compare_run TABLE --cancel-at ASKED

`TABLE` is a file that holds one `[[models]]` table: the model to try,
with its `weights_from` and `weights_dir`, and its weights already
fetched there. The service runs on folders of its own, on the repo's
settings with that table added, so the model in use is the repo's local
model, whose server must be up. The bench's ledger is your own: the
comparison writes its rows there, as the app's would.

With `--cancel-at`, the comparison is cancelled once the tried model has
been asked that many requests, then asked for again and watched to its
end. It must carry on from the rows already written.

Rule: the last comparison ends done, and `model.compared` gives it first,
for the tried model against the model in use, with one of the rule's
verdicts; the ledger gains exactly one comparison row, and no measured
row twice. With a cancel, the first ends cancelled.
"""

import argparse
import asyncio
import json
import re
import tempfile
import time
import tomllib
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app.config import load_config
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import LinkHelloReturns
from scripts.measure.coding_chat import ready
from scripts.measure.own_service import stop_service
from scripts.measure.own_service_built import start_built_service
from scripts.measure.own_settings import Own, own_settings
from scripts.measure.owner_link_numbers import HELLO
from scripts.measure.verdict import judged

IN_USE = "local"
VERDICTS = ("better", "worse", "no_clear_difference")
ENDED = ("done", "failed", "cancelled")
# A whole comparison measures the capture set on a model or two, one
# request at a time; the bake-off's measures took hours on this Mac.
COMPARE_S = 12 * 3600.0
_BETWEEN_S = 30.0
# The line the comparison gives while it asks a model, with how many of
# the set's requests it has judged so far in the operation's `done`.
_ASKING = re.compile(r"Asking (?P<name>[a-z0-9-]+)\.")


@dataclass(frozen=True, slots=True)
class Ended:
    """How one comparison operation ended: its state, and its failure if any."""

    state: str
    failure: JsonObject | None


def tried_settings(root: Path, table: str) -> Own:
    """Write the measurement's settings with the tried model's table added."""
    own = own_settings(root)
    own.settings.write_text(own.settings.read_text() + "\n" + table)
    return own


def tried_name(table: str) -> str:
    """Give the name of the model the table holds."""
    models = _toml_models(table)
    if len(models) != 1:
        raise SystemExit("The table file must hold exactly one [[models]] table.")
    name = models[0].get("name")
    if not isinstance(name, str):
        raise SystemExit("The model's table has no name.")
    return name


def _toml_models(table: str) -> list[JsonObject]:
    found = tomllib.loads(table).get("models")
    return cast(list[JsonObject], found) if isinstance(found, list) else []


def bakeoff_rows(ledger: Path) -> list[JsonObject]:
    """Give the bake-off's rows of the ledger, in order."""
    if not ledger.is_file():
        return []
    rows = [json.loads(line) for line in ledger.read_text().splitlines() if line]
    return [row for row in rows if row.get("kind") == "bakeoff"]


def row_key(row: JsonObject) -> tuple[str, str, str]:
    """Give what a measured row is of: its stage, its rule row, and its weights."""
    body = row["body"]
    assert isinstance(body, dict)
    return (str(body["stage"]), str(body["rule_hash"]), str(body["weights_sha256"]))


def judged_rows(added: Sequence[JsonObject]) -> tuple[str, bool]:
    """Say which rows the comparisons added, and whether none came twice."""
    keys = Counter(row_key(row) for row in added)
    stages = Counter(key[0] for key in keys.elements())
    twice = [key for key, count in keys.items() if count > 1]
    saw = f"rows added by stage {dict(stages)}; written twice {twice}"
    return saw, stages["comparison"] == 1 and not twice


def judged_comparison(
    ends: Sequence[Ended], newest: JsonObject | None, tried: str, cancelled: bool
) -> tuple[str, bool]:
    """Say how the comparisons ended and what was given, and whether it holds."""
    saw = f"ended {[(e.state, e.failure) for e in ends]}; newest comparison {newest}"
    first_held = not cancelled or (len(ends) == 2 and ends[0].state == "cancelled")
    held = (
        first_held
        and ends[-1].state == "done"
        and newest is not None
        and newest.get("model") == tried
        and newest.get("against") == IN_USE
        and newest.get("verdict") in VERDICTS
    )
    return saw, held


async def _linked(own: Own) -> OwnerSocketClient:
    link = OwnerSocketClient(own.store / SOCKET_FILE)
    hello = await link.hello(HELLO)
    if not isinstance(hello, LinkHelloReturns):
        await link.close()
        raise SystemExit(f"The service gave no hello: {hello}")
    return link


async def _call(
    link: OwnerSocketClient, call: str, params: JsonObject, act: bool
) -> JsonObject:
    answer = await (link.act if act else link.read)(call, params)
    if isinstance(answer, Refusal):
        raise SystemExit(f"{call} was refused: {answer}")
    return answer


async def _started(link: OwnerSocketClient, tried: str, request: str) -> str:
    params: JsonObject = {"request_id": request, "model": tried}
    started = await _call(link, "model.compare", params, act=True)
    operation = started["operation"]
    assert isinstance(operation, dict)
    return str(operation["id"])


async def _watched(
    link: OwnerSocketClient, operation_id: str, tried: str, cancel_at: int | None
) -> Ended:
    # Watches the operation to its end, and asks to cancel it once the
    # tried model has been asked `cancel_at` requests, if given.
    deadline = time.monotonic() + COMPARE_S
    asked_cancel = False
    while time.monotonic() < deadline:
        got = await _call(link, "operation.get", {"operation": operation_id}, False)
        operation = got["operation"]
        assert isinstance(operation, dict)
        state, done = str(operation["state"]), operation.get("done")
        line = _line(operation.get("line"))
        # Flushed, so a log written to a file shows the comparison moving.
        print(f"{state}: {done} of {operation.get('of')}: {line}", flush=True)
        if state in ENDED:
            failure = operation.get("failure")
            return Ended(state, failure if isinstance(failure, dict) else None)
        if cancel_at is not None and not asked_cancel:
            asked = _ASKING.search(line)
            if asked and asked["name"] == tried and _at_least(done, cancel_at):
                print(f"Cancelling at {done} asked.", flush=True)
                await _call(
                    link,
                    "operation.cancel",
                    {"request_id": f"cancel-{operation_id}", "operation": operation_id},
                    act=True,
                )
                asked_cancel = True
        await asyncio.sleep(_BETWEEN_S)
    raise SystemExit(f"The comparison did not end in {COMPARE_S:.0f} seconds.")


def _line(value: object) -> str:
    # A marked text's words, or nothing.
    if not isinstance(value, dict):
        return ""
    text = cast(JsonObject, value).get("text")
    return text if isinstance(text, str) else ""


def _at_least(done: object, least: int) -> bool:
    return isinstance(done, int) and done >= least


async def _compared(
    own: Own, tried: str, cancel_at: int | None
) -> tuple[list[Ended], JsonObject | None]:
    link = await _linked(own)
    try:
        ends: list[Ended] = []
        if cancel_at is not None:
            first = await _started(link, tried, "measure-compare-cancelled")
            ends.append(await _watched(link, first, tried, cancel_at))
        last = await _started(link, tried, "measure-compare")
        ends.append(await _watched(link, last, tried, None))
        shown = await _call(link, "model.compared", {}, act=False)
    finally:
        await link.close()
    comparisons = shown["comparisons"]
    assert isinstance(comparisons, list)
    newest = comparisons[0] if comparisons else None
    return ends, newest if isinstance(newest, dict) else None


def measured(
    own: Own, tried: str, cancel_at: int | None
) -> tuple[list[Ended], JsonObject | None]:
    """Run the service and the comparisons, and give how each ended and the newest."""
    child = start_built_service(own)
    try:
        ready(own, child)
        return asyncio.run(_compared(own, tried, cancel_at))
    finally:
        print(f"The service stopped with {stop_service(child)}.")


def main() -> int:
    """Measure a comparison, and judge how it ended and what it wrote."""
    parser = argparse.ArgumentParser(description="Measure one comparison of a model.")
    parser.add_argument("table", type=Path, help="file with the tried model's table")
    parser.add_argument("--cancel-at", type=int, help="tried requests before cancel")
    args = parser.parse_args()
    table = args.table.read_text()
    tried = tried_name(table)
    with tempfile.TemporaryDirectory(prefix="model-compare-") as folder:
        own = tried_settings(Path(folder), table)
        ledger = Path(load_config(own.settings).bench_dir) / "ledger.jsonl"
        before = len(bakeoff_rows(ledger))
        ends, newest = measured(own, tried, args.cancel_at)
        added = bakeoff_rows(ledger)[before:]
    cancelled = args.cancel_at is not None
    saw, held = judged_comparison(ends, newest, tried, cancelled)
    saw_rows, rows_held = judged_rows(added)
    rule = (
        ("the first ends cancelled; " if cancelled else "")
        + f"the last ends done; model.compared gives {tried} against {IN_USE}"
        " with one of the rule's verdicts; the ledger gains one comparison row"
        " and no measured row twice"
    )
    return judged(
        f"A comparison of {tried} through the link",
        f"{saw}; {saw_rows}",
        rule,
        held and rows_held,
    )


if __name__ == "__main__":
    raise SystemExit(main())
