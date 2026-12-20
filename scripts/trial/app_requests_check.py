"""Check what the trial app sent while the trial copy was killed against what it saved.

The trial app, started with `--record`, writes every line it sends and gets.
After a kill session, this reads that recording and the trial copy's store,
read only, and checks the acts the app made, by their request ids:

- An act sent again went with the same params, so a repeat after a cut is
  the same act and is done once. Only `confirm`, the answer to a challenge
  the service gave for that act, may come on a repeat.
- An act the service answered with a result is saved under its request id,
  so nothing the app was told is done is lost across a kill.
- Each saved act is saved for the call the app sent it as.

    uv run python -m scripts.trial.app_requests_check \
        recording.jsonl ~/.lamplighter-trial/store

It prints each problem, never a param's value, and exits 1 if there is one.
"""

import argparse
import json
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

from lamplighter.ports.json_value import JsonObject, JsonValue


@dataclass(frozen=True, slots=True)
class Sent:
    """One act the app sent, without its `confirm`, and whether it was answered done."""

    request_id: str
    call: str
    params: JsonObject
    done: bool


def acts_sent(recording: Path) -> list[Sent]:
    """Give the acts the app sent, in order, each with how it was answered.

    Request numbers start again on each connection, which begins with the
    app's `link.hello`, so an answer is matched within its connection.
    """
    sent: list[Sent] = []
    waiting: dict[JsonValue, int] = {}
    for text in recording.read_text(encoding="utf-8").splitlines():
        recorded = json.loads(text)
        line: JsonObject = recorded["line"]
        if recorded["from"] == "client":
            if line.get("method") == "link.hello":
                waiting.clear()
            params = line.get("params")
            if isinstance(params, dict) and isinstance(params.get("request_id"), str):
                waiting[line.get("id")] = len(sent)
                asked = {
                    key: value for key, value in params.items() if key != "confirm"
                }
                sent.append(
                    Sent(str(params["request_id"]), str(line["method"]), asked, False)
                )
        elif "result" in line and line.get("id") in waiting:
            at = waiting.pop(line.get("id"))
            act = sent[at]
            sent[at] = Sent(act.request_id, act.call, act.params, True)
    return sent


def acts_saved(store: Path) -> dict[str, str]:
    """Give each act the store saved, by request id, with its call."""
    path = (store / "state.db").resolve()
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "SELECT request_id, call FROM act_requests"
        ).fetchall()
    finally:
        connection.close()
    return {str(request_id): str(call) for request_id, call in rows}


def problems(sent: list[Sent], saved: dict[str, str]) -> list[str]:
    """Give each rule an act broke, naming the act by its call and request id."""
    found: list[str] = []
    first: dict[str, Sent] = {}
    for act in sent:
        earlier = first.setdefault(act.request_id, act)
        if earlier.params != act.params or earlier.call != act.call:
            found.append(
                f"{act.call} {act.request_id} was sent again with other params"
            )
        if act.done and act.request_id not in saved:
            found.append(
                f"{act.call} {act.request_id} was answered done but is not saved"
            )
        if saved.get(act.request_id, act.call) != act.call:
            found.append(
                f"{act.call} {act.request_id} is saved as {saved[act.request_id]}"
            )
    # One line for each problem, however many times an act was sent.
    return list(dict.fromkeys(found))


def main(argv: list[str]) -> int:
    """Check one recording against one store, print the problems, and fail on any."""
    parser = argparse.ArgumentParser(prog="app_requests_check", description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("store", type=Path, help="the trial copy's store folder")
    args = parser.parse_args(argv)
    sent = acts_sent(args.recording)
    found = problems(sent, acts_saved(args.store))
    for problem in found:
        print(problem)
    done = sum(act.done for act in sent)
    print(f"{len(sent)} acts sent, {done} answered done, {len(found)} problems")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
