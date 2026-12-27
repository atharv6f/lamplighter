"""Measures the owner link on this Mac, on a copy of your store.

    uv run python -m scripts.measure.owner_link_numbers
    uv run python -m scripts.measure.owner_link_numbers --first-status

The first form copies your store's database and owner file into a new
folder, with SQLite's backup from a connection that only reads, so it
runs while the service runs and never writes your store. On the copy it
starts the reader as the app does, through the real command, and gives:

- the longest line the socket takes, and that one byte more is refused;
- how long `status.get` takes, the slowest tenth of 100 calls, through
  the reader and through the running service's own socket when it is up;
- how long one tick of the watcher's marks takes;
- how long `search.find` takes to its end, for a word in most chats and
  for one in none, which reads every saved message;
- that every read answers, every act is refused, and no saved file of
  the copy changes by a byte.

The second form watches the service's socket while you log in or restart
the service, and gives when the socket first answered and each state the
status went through. Nothing leaves this Mac: only numbers are printed.
"""

import argparse
import asyncio
import functools
import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters import SystemClock
from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.adapters.sqlite import (
    SqliteEventLog,
    SqliteInbox,
    SqliteJobLedger,
    SqliteOperationStore,
    SqliteOutbox,
    open_read_only,
)
from lamplighter.app.config import load_config
from lamplighter.app.link import LinkStores, OwnParts, WireSources, wired
from lamplighter.app.link.marks import every_mark
from lamplighter.app.link.versions_shown import versions_shown
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.main import bare_artifact_stores, config_store, rollout_ledger
from lamplighter.app.owner import Owner, read_owner
from lamplighter.app.reader import ReaderFacts, reader_link
from lamplighter.app.service_log import log_shown
from lamplighter.core import UPCASTERS
from lamplighter.core.event_types import REPLY_READY
from lamplighter.ports import USER_MESSAGE, Failure, owner_records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import FRAME_BYTES, Refusal
from lamplighter.ports.owner_records import (
    ClientInfo,
    LinkHelloParams,
    LinkHelloReturns,
    WatchCaughtUpParams,
)
from scripts.measure.lamplighter_cli import command_line
from scripts.measure.own_settings import REPO_ROOT, SETTINGS, own_settings

HELLO = LinkHelloParams(
    protocols=(1,), client=ClientInfo(name="measure", version="0.0.1")
)
HELLO_CLIENT: JsonObject = {"name": "measure", "version": "0.0.1"}
# The targets the design set, in milliseconds.
STATUS_MS = 20.0
MARKS_MS = 50.0
STATUS_CALLS = 100
MARK_TICKS = 20
# Past this a search needs an index: a second copy of every chat's text.
SEARCH_MS = 300.0
SEARCH_CALLS = 20
# Made-up words that cost a search the most. A word in most English chats
# fills a page of hits; a word in none finds nothing, so the search reads
# every saved message and reply before it ends.
SEARCH_WORDS = ("the", "zqxjvkwph")
# The reads the link offers today, each with params that fit it.
READS: dict[str, JsonObject] = {
    "status.get": {},
    "attention.list": {},
    "notice.list": {},
    "operation.list": {},
}
# SQLite's own files beside a database in WAL mode, which any reader makes.
SQLITE_SIDE_FILES = frozenset({"state.db-wal", "state.db-shm"})
# Far longer than a start, a stop or a status takes.
WAIT_S = 30.0
# How often the first status is asked for, and for how long at most.
POLL_S = 0.05
FIRST_STATUS_S = 180.0


@dataclass
class Numbers:
    """What the measurements found: wrong answers, and times over their target.

    Both fail the run. They are kept apart since a test on a loaded machine
    can judge the answers but not the times.
    """

    lines: list[str]
    problems: list[str]
    slow: list[str]

    def say(self, line: str) -> None:
        """Print a line and keep it."""
        print(line, flush=True)
        self.lines.append(line)

    def fail(self, problem: str) -> None:
        """Print a wrong answer and keep it."""
        self.say(f"FAIL: {problem}")
        self.problems.append(problem)

    def too_slow(self, problem: str) -> None:
        """Print a time over its target and keep it."""
        self.say(f"FAIL: {problem}")
        self.slow.append(problem)


def copy_store(source: Path, into: Path) -> None:
    """Copy the database and the owner file of the store at `source` into `into`."""
    reading = open_read_only(source / "state.db", 5.0)
    if isinstance(reading, Failure):
        raise SystemExit(reading.message)
    try:
        copy = sqlite3.connect(into / "state.db")
        try:
            reading.backup(copy)
        finally:
            copy.close()
    finally:
        reading.close()
    owner = source / "owner.toml"
    if owner.exists():
        shutil.copy2(owner, into / "owner.toml")


def saved_files(store: Path) -> dict[str, str]:
    """Give the hash of each file of the store but SQLite's own side files."""
    return {
        str(path.relative_to(store)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(store.rglob("*"))
        if path.is_file() and path.name not in SQLITE_SIDE_FILES
    }


def slowest_tenth(times_ms: Sequence[float]) -> float:
    """Give the time at the start of the slowest tenth: nine in ten are faster."""
    ordered = sorted(times_ms)
    return ordered[int(len(ordered) * 0.9)]


async def _greeted(socket: Path) -> OwnerSocketClient:
    link = OwnerSocketClient(socket)
    hello = await link.hello(HELLO)
    if not isinstance(hello, LinkHelloReturns):
        await link.close()
        raise SystemExit(f"No hello at {socket}: {hello}")
    return link


async def _answers(socket: Path) -> bool:
    link = OwnerSocketClient(socket)
    try:
        return isinstance(await link.hello(HELLO), LinkHelloReturns)
    finally:
        await link.close()


async def status_times(socket: Path) -> list[float]:
    """Time `status.get` through the socket, once per call, in milliseconds."""
    link = await _greeted(socket)
    times: list[float] = []
    try:
        for _ in range(STATUS_CALLS):
            start = time.perf_counter()
            found = await link.read("status.get", {})
            times.append((time.perf_counter() - start) * 1000)
            if isinstance(found, Refusal):
                raise SystemExit(f"status.get was refused: {found}")
    finally:
        await link.close()
    return times


async def search_times(socket: Path, words: str) -> tuple[list[float], int]:
    """Time `search.find` for `words` through the socket; give the times and hits."""
    link = await _greeted(socket)
    times: list[float] = []
    hits = 0
    try:
        for _ in range(SEARCH_CALLS):
            start = time.perf_counter()
            found = await link.read("search.find", {"words": words})
            times.append((time.perf_counter() - start) * 1000)
            if isinstance(found, Refusal):
                raise SystemExit(f"search.find was refused: {found}")
            found_hits = found["hits"]
            assert isinstance(found_hits, list)
            hits = len(found_hits)
    finally:
        await link.close()
    return times, hits


def searched_texts(store: Path) -> int:
    """Count the saved messages and replies a search reads, on the copy."""
    connection = open_read_only(store / "state.db", 5.0)
    if isinstance(connection, Failure):
        raise SystemExit(connection.message)
    try:
        row = connection.execute(
            "SELECT count(*) FROM events WHERE type IN (?, ?)",
            (USER_MESSAGE, REPLY_READY),
        ).fetchone()
    finally:
        connection.close()
    return int(row[0])


async def _answer_to(socket: Path, content_bytes: int) -> bytes:
    # A hello, then a status.get whose line holds `content_bytes` before its
    # line feed. The padding is a param the call does not take, so a line
    # that is taken is answered with bad_request; one that is not ends the
    # connection with no answer.
    reader, writer = await asyncio.open_unix_connection(socket, limit=FRAME_BYTES)
    try:
        hello = _frame(1, "link.hello", {"protocols": [1], "client": HELLO_CLIENT})
        writer.write(hello + b"\n")
        await reader.readline()
        bare = len(_frame(2, "status.get", {"pad": ""}))
        line = _frame(2, "status.get", {"pad": "x" * (content_bytes - bare)})
        assert len(line) == content_bytes
        writer.write(line + b"\n")
        await writer.drain()
        return await asyncio.wait_for(reader.readline(), WAIT_S)
    finally:
        writer.close()


def _frame(number: int, method: str, params: JsonObject) -> bytes:
    request = {"jsonrpc": "2.0", "id": number, "method": method, "params": params}
    return json.dumps(request).encode()


async def line_limit(socket: Path, numbers: Numbers) -> None:
    """Say whether the longest line is taken and one byte more is refused."""
    taken = await _answer_to(socket, FRAME_BYTES)
    refused = await _answer_to(socket, FRAME_BYTES + 1)
    numbers.say(
        f"Line of {FRAME_BYTES} bytes: {'answered' if taken else 'NOT answered'}."
        f" One byte more: {'answered' if refused else 'refused'}."
    )
    if not taken or refused:
        numbers.fail("the socket's line limit is not the one the link gives")


async def reader_law(socket: Path, numbers: Numbers) -> None:
    """Check that every read answers, a watch catches up, and every act is refused."""
    link = await _greeted(socket)
    try:
        for call, params in READS.items():
            found = await link.read(call, params)
            if isinstance(found, Refusal):
                numbers.fail(f"the read {call} was refused: {found.reason}")
        start = time.perf_counter()
        changes = await _caught_up(link)
        took = time.perf_counter() - start
        numbers.say(
            f"A watch from the start caught up {changes} changes in {took:.2f} s."
        )
        acts = [name for name, row in owner_records.CALLS.items() if row.kind == "act"]
        for call in acts:
            refused = await link.act(call, {"request_id": f"measure-{call}"})
            if not isinstance(refused, Refusal) or refused.reason != "read_only_reader":
                numbers.fail(f"the act {call} was not refused as the reader refuses")
        numbers.say(f"Every act of the contract ({len(acts)}) was asked and judged.")
    finally:
        await link.close()


async def _caught_up(link: OwnerSocketClient) -> int:
    watch = await link.watch(0)
    if isinstance(watch, Refusal):
        raise SystemExit(f"The watch was refused: {watch}")
    changes = 0
    while not isinstance(message := await watch.stream.next(), WatchCaughtUpParams):
        if message is None:
            raise SystemExit("The watch ended before it caught up.")
        changes += 1
    await watch.stream.close()
    return changes


async def mark_times(settings: Path, store: Path) -> list[float]:
    """Time one tick of the watcher's marks on the copy, in milliseconds."""
    config = load_config(settings)
    connection = open_read_only(store / "state.db", 5.0)
    if isinstance(connection, Failure):
        raise SystemExit(connection.message)
    limit = config.store.max_record_bytes
    clock = SystemClock()
    stores = LinkStores(
        log=SqliteEventLog(connection, UPCASTERS, limit),
        inbox=SqliteInbox(connection, limit),
        outbox=SqliteOutbox(connection, clock, limit),
        jobs=SqliteJobLedger(connection),
        operations=SqliteOperationStore(connection, limit),
        artifacts=bare_artifact_stores(connection, clock, limit),
        connection=connection,
    )
    owner = read_owner(store)
    # The settings' mark reads the ledger, as the reader's does.
    rollout = rollout_ledger(str(store))
    facts = ReaderFacts(
        owner=Owner() if isinstance(owner, Failure) else owner,
        day_caps=config.service.day_caps,
        code_revision="measure",
        other_version="measure",
        trace_setting=config.traces.phoenix_url,
        log=log_shown(config.service.instance),
        versions=functools.partial(versions_shown, settings, rollout),
    )
    try:
        # The wires the reader runs, so the marks are the reader's own.
        sources = WireSources(
            config,
            settings,
            store,
            clock,
            "measure",
            stores,
            configs=config_store(str(store)),
            rollout=rollout,
            service=None,
            built=OwnParts(),
        )
        link = await reader_link(stores, facts, clock, wired(WIRES, sources))
        if isinstance(link, Failure):
            raise SystemExit(link.message)
        times: list[float] = []
        for _ in range(MARK_TICKS):
            start = time.perf_counter()
            marks = await every_mark(link.context)
            times.append((time.perf_counter() - start) * 1000)
            if isinstance(marks, Failure):
                raise SystemExit(marks.message)
        return times
    finally:
        connection.close()


def start_reader(settings: Path, socket: Path) -> subprocess.Popen[str]:
    """Start the reader as the app does, and wait for its line that it is up."""
    reader = subprocess.Popen(
        command_line(settings, "reader", "--socket", str(socket)),
        cwd=REPO_ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert reader.stdout is not None
    line = json.loads(reader.stdout.readline())
    if line.get("ok") is not True:
        reader.kill()
        raise SystemExit(f"The reader did not start: {line}")
    return reader


def stop_reader(reader: subprocess.Popen[str]) -> int:
    """Close the reader's input, as the app does when it quits; give its exit code."""
    assert reader.stdin is not None
    reader.stdin.close()
    return reader.wait(timeout=WAIT_S)


async def _on_the_reader(socket: Path, numbers: Numbers) -> None:
    await line_limit(socket, numbers)
    times = await status_times(socket)
    _judge_status("the reader", times, numbers)
    await reader_law(socket, numbers)
    await _search(socket, "the reader", numbers)


async def _search(socket: Path, where: str, numbers: Numbers) -> None:
    for words in SEARCH_WORDS:
        times, hits = await search_times(socket, words)
        tenth = slowest_tenth(times)
        numbers.say(
            f"search.find through {where} for {words!r}, {hits} hits:"
            f" slowest tenth from {tenth:.1f} ms, slowest {max(times):.1f} ms,"
            f" of {len(times)} calls."
        )
        if tenth > SEARCH_MS:
            numbers.too_slow(f"search.find through {where} is over {SEARCH_MS} ms")


def _judge_status(where: str, times: Sequence[float], numbers: Numbers) -> None:
    tenth = slowest_tenth(times)
    numbers.say(
        f"status.get through {where}: slowest tenth from {tenth:.1f} ms,"
        f" slowest {max(times):.1f} ms, of {len(times)} calls."
    )
    if tenth > STATUS_MS:
        numbers.too_slow(f"status.get through {where} is over {STATUS_MS} ms")


def measure(source: Path, root: Path) -> Numbers:
    """Run every measurement on a copy of the store at `source`, made in `root`."""
    numbers = Numbers([], [], [])
    own = own_settings(root)
    copy_store(source, own.store)
    before = saved_files(own.store)
    numbers.say(f"The copy holds {searched_texts(own.store)} messages and replies.")
    socket = root / "r.sock"
    reader = start_reader(own.settings, socket)
    try:
        asyncio.run(_on_the_reader(socket, numbers))
    finally:
        code = stop_reader(reader)
    if code != 0 or socket.exists():
        numbers.fail(
            f"the reader ended with {code}, its socket left: {socket.exists()}"
        )
    changed = sorted(
        name for name, sha in saved_files(own.store).items() if before.get(name) != sha
    )
    if changed or set(saved_files(own.store)) != set(before):
        numbers.fail(f"the reader changed saved files: {changed}")
    else:
        numbers.say(f"No saved file changed ({len(before)} files hashed).")
    marks = asyncio.run(mark_times(own.settings, own.store))
    numbers.say(
        f"One tick of the marks: slowest {max(marks):.1f} ms of {len(marks)} ticks."
    )
    if max(marks) > MARKS_MS:
        numbers.too_slow(f"a tick of the marks is over {MARKS_MS} ms")
    service = source / SOCKET_FILE
    if asyncio.run(_answers(service)):
        _judge_status("the service", asyncio.run(status_times(service)), numbers)
        asyncio.run(_search(service, "the service", numbers))
    else:
        numbers.say("The service does not answer: its status was not timed.")
    return numbers


async def first_status(socket: Path) -> list[tuple[float, str]]:
    """Give when the socket first answered, then each state the status went through."""
    start = time.monotonic()
    seen: list[tuple[float, str]] = []
    while time.monotonic() - start < FIRST_STATUS_S:
        link = OwnerSocketClient(socket)
        try:
            if isinstance(await link.hello(HELLO), LinkHelloReturns):
                if not seen:
                    seen.append((time.monotonic() - start, "answered"))
                state = await _state(link)
                if state is not None and state != seen[-1][1]:
                    seen.append((time.monotonic() - start, state))
                if state == "serving":
                    return seen
        finally:
            await link.close()
        await asyncio.sleep(POLL_S)
    return seen


async def _state(link: OwnerSocketClient) -> str | None:
    found = await link.read("status.get", {})
    if isinstance(found, Refusal):
        return None
    status = found["status"]
    assert isinstance(status, dict)
    state = status["state"]
    assert isinstance(state, str)
    return state


def main(argv: Sequence[str] | None = None) -> int:
    """Run the measurements this command line asks for; 0 when each passed."""
    parser = argparse.ArgumentParser(description="Measure the owner link.")
    parser.add_argument("--first-status", action="store_true")
    parser.add_argument("--store", type=Path, help="the store to copy, if not yours")
    args = parser.parse_args(argv)
    source = args.store or Path(load_config(SETTINGS).store.dir).expanduser()
    if args.first_status:
        for at, what in asyncio.run(first_status(source / SOCKET_FILE)):
            print(f"{at:7.2f} s  {what}")
        return 0
    root = Path(tempfile.mkdtemp(prefix="ll", dir="/tmp"))
    try:
        numbers = measure(source, root)
    finally:
        shutil.rmtree(root)
    failed = len(numbers.problems) + len(numbers.slow)
    print("PASSED" if not failed else f"FAILED: {failed}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
