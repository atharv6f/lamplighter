"""Makes a job from the form on the running service, as the app does, and runs it.

    uv run python -m scripts.measure.job_form_run draft --store <store folder>
    uv run python -m scripts.measure.job_form_run run --store <store folder> --job <id>

`draft` sends the form a new job's page sends, `job.draft`, to the
service you run, and waits while a model drafts the job's check and the
service tries it on planted cases. It prints the draft as the Jobs page
shows it, and what drafting cost. Nothing is in force yet: you save the
draft in the app, which asks for your strong yes.

`run` presses Run now on the saved job, confirms the press as the app
does, and waits for the run to end. It prints the occurrence, the run
and how its check judged it. A reply kept on the Mac leaves its
occurrence running until an app shows it, so the wait ends with the run.

Rule: the draft ends done with a check drafted by a model and tried on
its planted cases; once saved, the job runs once by hand and its check
judges the run; drafting and the run cost under $1 in all.
"""

import argparse
import asyncio
import json
import time
from pathlib import Path

from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import LinkHelloReturns
from scripts.measure.owner_link_numbers import HELLO

# A made-up job that reads nothing and changes nothing: one short line,
# kept on the Mac. It may change nothing, so its check has little to judge
# beyond the reply itself.
FORM: JsonObject = {
    "name": "Morning line",
    "brief": "Write one short line wishing me a good morning. Use no tool.",
    "times": ["08:00"],
    "reply_place": "mac",
    "kept_here": False,
    "mode": "read_only",
    "draft_check": True,
}
# Drafting asks a model once and tries the check on a few planted cases.
DRAFT_S = 600.0
# One short run, with its check.
RUN_S = 600.0
ENDED_OPERATION = ("done", "failed", "cancelled")
ENDED_OCCURRENCE = ("ok", "failed", "delivery_failed", "refused", "skipped", "expired")
_LOOK_S = 3.0


async def _linked(store: Path) -> OwnerSocketClient:
    # Connects to the service as the app does, with a hello.
    link = OwnerSocketClient(store / SOCKET_FILE)
    hello = await link.hello(HELLO)
    if not isinstance(hello, LinkHelloReturns):
        await link.close()
        raise SystemExit(f"The service gave no hello: {hello}")
    return link


async def _pressed(
    link: OwnerSocketClient, call: str, params: JsonObject
) -> JsonObject:
    # Sends an act and answers its press challenge once, as the app's
    # button does. A stronger challenge is not answered here.
    answer = await link.act(call, params)
    if isinstance(answer, Refusal) and answer.challenge is not None:
        lines = [line.text for line in answer.challenge.statement]
        print(f"{call} asked: {lines}", flush=True)
        confirm: JsonObject = {"challenge": answer.challenge.id}
        answer = await link.act(call, {**params, "confirm": confirm})
    if isinstance(answer, Refusal):
        raise SystemExit(f"{call} was refused: {answer}")
    return answer


async def _operation_ended(link: OwnerSocketClient, operation_id: str) -> JsonObject:
    deadline = time.monotonic() + DRAFT_S
    while time.monotonic() < deadline:
        got = await link.read("operation.get", {"operation": operation_id})
        if isinstance(got, Refusal):
            raise SystemExit(f"operation.get was refused: {got}")
        operation = got["operation"]
        assert isinstance(operation, dict)
        line = operation.get("line")
        print(f"Drafting is {operation['state']}: {line}", flush=True)
        if operation["state"] in ENDED_OPERATION:
            return operation
        await asyncio.sleep(_LOOK_S)
    raise SystemExit(f"Drafting did not end in {DRAFT_S:.0f} seconds.")


async def _draft(store: Path) -> bool:
    link = await _linked(store)
    try:
        params: JsonObject = {"form": FORM, "request_id": f"form-{int(time.time())}"}
        started = await _pressed(link, "job.draft", params)
        operation = started["operation"]
        assert isinstance(operation, dict)
        ended = await _operation_ended(link, str(operation["id"]))
    finally:
        await link.close()
    _show("The drafting ended", ended)
    return ended["state"] == "done"


async def _run_ended(link: OwnerSocketClient, job: str, key: JsonValue) -> JsonObject:
    # A reply kept on the Mac closes its occurrence only once an app or a
    # terminal chat has shown it, so the wait is for the run's own end.
    deadline = time.monotonic() + RUN_S
    while time.monotonic() < deadline:
        got = await link.read("job.runs", {"job": job})
        if isinstance(got, Refusal):
            raise SystemExit(f"job.runs was refused: {got}")
        occurrence = _row(got["occurrences"], "key", key)
        run = None if occurrence is None else _row(got["runs"], "id", occurrence["run"])
        state = "not saved yet" if occurrence is None else occurrence["state"]
        print(f"The run by hand is {state}.", flush=True)
        if occurrence is not None and state in ENDED_OCCURRENCE:
            return got
        if run is not None and run["ended_at"] is not None:
            return got
        await asyncio.sleep(_LOOK_S)
    raise SystemExit(f"The run did not end in {RUN_S:.0f} seconds.")


def _row(rows: JsonValue, field: str, value: JsonValue) -> JsonObject | None:
    assert isinstance(rows, list)
    return next(
        (row for row in rows if isinstance(row, dict) and row[field] == value), None
    )


async def _run(store: Path, job: str) -> bool:
    link = await _linked(store)
    try:
        params: JsonObject = {"job": job, "request_id": f"run-{int(time.time())}"}
        pressed = await _pressed(link, "job.run_now", params)
        occurrence = pressed["occurrence"]
        assert isinstance(occurrence, dict)
        runs = await _run_ended(link, job, occurrence["key"])
    finally:
        await link.close()
    _show("The job's runs", runs)
    ended = _row(runs["occurrences"], "key", occurrence["key"])
    assert ended is not None
    run = _row(runs["runs"], "id", ended["run"])
    return _passed(run)


def _passed(run: JsonObject | None) -> bool:
    # The rule: the run ended done and its check judged it a pass.
    if run is None or run["reason"] != "done":
        return False
    verdict = run["verdict"]
    return isinstance(verdict, dict) and verdict["outcome"] == "pass"


def _show(title: str, value: JsonValue) -> None:
    print(f"{title}:\n{json.dumps(value, indent=2)}", flush=True)


def main() -> int:
    """Draft the form's job, or run a saved job once, on the service you run.

    Exits 0 only when the draft ended done, or the run ended done and passed.
    """
    parser = argparse.ArgumentParser(
        description="Make a job from the form, or run it once."
    )
    parser.add_argument("step", choices=("draft", "run"))
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--job")
    args = parser.parse_args()
    if args.step == "draft":
        return 0 if asyncio.run(_draft(args.store)) else 1
    if args.job is None:
        parser.error("run needs --job")
    return 0 if asyncio.run(_run(args.store, args.job)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
