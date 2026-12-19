"""Turns a recording of the trial app's talk with the trial copy into a fixture.

The trial app, started with `--record <file>`, writes every line to and from
the trial copy. This script reads that file and writes a fixture holding what
the service really answered: the hello, the status and lists of the watch's
first snapshot, and every other read with its params and answer. A fixture
made this way shows a screen as the real service fills it, beside the
hand-written fixture that shows what the page expects. The trial copy holds
only made-up data, so the fixture does too.

Usage:
    uv run python scripts/fixture_from_recording.py <recording.jsonl> \
        --screen Chat --route '{"chat": "ses_..."}' --out <fixture.json>
"""

import argparse
import json
from pathlib import Path
from typing import Any, cast

from lamplighter.ports import owner_records as r

# The watch's first snapshot fills these tables of the store.
_SNAPSHOT_TABLES = ("status", "questions", "attention", "waiting")

type Line = dict[str, Any]


def answered_calls(lines: list[Line]) -> list[tuple[Line, Line]]:
    """Each request of the client with the service's answer to it, in the
    order they were answered. A request never answered is left out."""
    asked: dict[object, Line] = {}
    pairs: list[tuple[Line, Line]] = []
    for record in lines:
        line = cast(Line, record["line"])
        if record["from"] == "client" and "id" in line:
            asked[line["id"]] = line
        elif record["from"] == "service" and line.get("id") in asked:
            pairs.append((asked.pop(line["id"]), line))
    return pairs


def fixture_answer(response: Line) -> Line:
    """A JSON-RPC response as a fixture writes an answer: the result, or the
    refusal's data."""
    if "error" in response:
        return {"error": response["error"]["data"]}
    return {"result": response["result"]}


def fixture_from(lines: list[Line], screen: str, route: object) -> Line:
    """The fixture the recorded talk makes, for one screen and route."""
    fixture: Line = {"screen": screen, "route": route, "source": "main"}
    records: Line = {}
    reads: list[Line] = []
    for request, response in answered_calls(lines):
        method = request["method"]
        if method == "link.hello" and "result" in response:
            fixture["hello"] = response["result"]
        elif method == "watch.open" and "result" in response:
            snapshot = response["result"]
            records |= {table: snapshot[table] for table in _SNAPSHOT_TABLES}
        elif method in r.CALLS and r.CALLS[method].kind == "read":
            answer = fixture_answer(response)
            reads.append(
                {"method": method, "params": request["params"], "answer": answer}
            )
    status = records.get("status")
    fixture["now"] = status["now"] if status else "2026-12-09T14:15:04Z"
    fixture["watcher"] = "serving" if status else "connecting"
    size = {"width": 1440, "height": 900}
    return fixture | {"records": records, "reads": reads, "app": size}


def main() -> None:
    """Reads the recording, the screen's name and route, and writes the fixture."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("--screen", required=True)
    parser.add_argument(
        "--route", required=True, help="the route as a fixture writes it, in JSON"
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    text = cast(Path, args.recording).read_text()
    lines = [cast(Line, json.loads(line)) for line in text.splitlines() if line]
    fixture = fixture_from(
        lines, cast(str, args.screen), json.loads(cast(str, args.route))
    )
    cast(Path, args.out).write_text(
        json.dumps(fixture, ensure_ascii=False, indent=1) + "\n"
    )


if __name__ == "__main__":
    main()
