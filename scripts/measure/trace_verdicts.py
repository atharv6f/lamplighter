"""Sends a session's spans to a Phoenix of its own, and finds the verdict on each run.

    uv run python -m scripts.measure.trace_verdicts
    uv run python -m scripts.measure.trace_verdicts STORE SESSION

With no arguments, the real chat on the real model does a small chore on
folders of its own, about two model calls. With a store folder and a
session id, such as a copy of a job's session that
`lamplighter store export` made, that session is read and nothing is
written in it. Either way its spans go to a Phoenix started on a new
temporary folder and two free ports, so your own Phoenix is not touched,
and are read back from it.

Rule: each run span shows the three check attributes and has a `check`
span under it with the same three. Every run in the log holds exactly one
`check_verdict`.
"""

import asyncio
import shutil
import sys
import tempfile
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx

from lamplighter.adapters.in_memory import InMemoryTraceCursor
from lamplighter.adapters.phoenix import PhoenixSink
from lamplighter.adapters.sqlite import SqliteEventLog, open_database
from lamplighter.adapters.system_clock import SystemClock
from lamplighter.core import UPCASTERS, TraceProjector
from lamplighter.core.span_names import (
    CHECK_ID,
    CHECK_OUTCOME,
    CHECK_SPAN,
    CHECK_STRENGTH,
)
from lamplighter.ports import RUN_STARTED, Event, Failure
from scripts.measure.chat_session import chat
from scripts.measure.own_settings import own_settings
from scripts.measure.session_cost import MOST_RECORD_BYTES, spent
from scripts.measure.verdict import judged
from tests.phoenix_process import running_phoenix
from tests.projector_kit import ListedLog

SESSION = "measure-trace-verdicts"
ASK = "With write_file, write the file note.txt with the one line: Water the plants."
CHECK_KEYS = (CHECK_OUTCOME, CHECK_STRENGTH, CHECK_ID)
PROJECT = "lamplighter"


def read_session(store: Path, session: str) -> tuple[Event, ...]:
    """Give the session's events from the store's database, writing nothing."""
    connection = open_database(store / "state.db", 5.0)
    if isinstance(connection, Failure):
        raise SystemExit(connection.message)
    try:
        events = asyncio.run(
            SqliteEventLog(connection, UPCASTERS, MOST_RECORD_BYTES).read(session, 0)
        )
    finally:
        connection.close()
    if isinstance(events, Failure):
        raise SystemExit(events.message)
    return events


def sent(url: str, events: Sequence[Event]) -> None:
    """Pass over the events into the Phoenix at `url` until a pass sends nothing."""

    async def passes() -> None:
        async with httpx.AsyncClient(trust_env=False) as http:
            sink = PhoenixSink(url, PROJECT, http, SystemClock())
            projector = TraceProjector(ListedLog(events), sink, InMemoryTraceCursor())
            while True:
                done = await projector.run_pass()
                if isinstance(done, Failure):
                    raise SystemExit(f"Phoenix refused the spans: {done.message}")
                if done.events == 0:
                    return

    asyncio.run(passes())


def runs_judged(rows: list[dict[str, Any]]) -> tuple[list[str], bool]:
    """Say, for each run span Phoenix holds, what check attributes it shows."""
    runs = [row for row in rows if row["span_kind"] == "AGENT"]
    lines: list[str] = []
    held = bool(runs)
    for run in runs:
        shown = {key: run["attributes"].get(key) for key in CHECK_KEYS}
        checks = [
            row
            for row in rows
            if row["name"] == CHECK_SPAN
            and row["parent_id"] == run["context"]["span_id"]
        ]
        same = len(checks) == 1 and all(
            checks[0]["attributes"].get(key) == shown[key] for key in CHECK_KEYS
        )
        lines.append(f"run span {shown}, check spans under it {len(checks)}")
        held = held and None not in shown.values() and same
    return lines, held


def verdicts_a_run(events: Sequence[Event]) -> dict[str, int]:
    """Count the `check_verdict` events of each run the log started."""
    runs = [event.run_id for event in events if event.type == RUN_STARTED]
    verdicts = Counter(e.run_id for e in events if e.type == "check_verdict")
    return {run: verdicts[run] for run in runs if run is not None}


def judge(events: Sequence[Event], folder: Path) -> int:
    """Send the events to a Phoenix of their own, read the spans back, and judge."""
    with running_phoenix(folder / "phoenix") as phoenix:
        sent(phoenix.url, events)
        rows = phoenix.spans(PROJECT)
    lines, spans_held = runs_judged(rows)
    per_run = verdicts_a_run(events)
    once = bool(per_run) and all(count == 1 for count in per_run.values())
    saw = f"{'; '.join(lines)}. Verdicts a run in the log: {per_run}"
    rule = (
        "each run span has the three attributes and one check span; one verdict a run"
    )
    return judged("10. The verdict in Phoenix", saw, rule, spans_held and once)


def main() -> int:
    """Judge the session named, or a chat chore of folders of its own."""
    root = Path(tempfile.mkdtemp())
    try:
        if len(sys.argv) == 3:
            return judge(read_session(Path(sys.argv[1]), sys.argv[2]), root)
        own = own_settings(root)
        chat(own.settings, SESSION, [ASK])
        spent(own.store, SESSION)
        return judge(read_session(own.store, SESSION), root)
    finally:
        shutil.rmtree(root)


if __name__ == "__main__":
    raise SystemExit(main())
