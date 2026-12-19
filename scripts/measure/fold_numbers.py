"""Times a long session's fold and a watch's catch up, on a copy of your store.

    uv run python -m scripts.measure.fold_numbers

It copies your store's database and owner file into a new folder, as the
owner link's measurement does, so it runs while the service runs and
never writes your store. On the copy it starts the reader through the
real command, as the app does, and gives:

- how long `session.get` takes for your longest session, which folds it
  from its first event;
- how long a watch opened 10,000 events behind the newest takes to catch
  up, and how many messages of changes it sent.

Nothing leaves this Mac: only counts and times are printed, never a
session's id or a word of it.
"""

import argparse
import asyncio
import shutil
import sys
import tempfile
import time
from pathlib import Path

from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.sqlite import SqliteEventLog, open_read_only
from lamplighter.app.config import load_config
from lamplighter.core import UPCASTERS
from lamplighter.ports import Failure, side_log_id
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import LinkHelloReturns, WatchCaughtUpParams
from scripts.measure.own_settings import SETTINGS, own_settings
from scripts.measure.owner_link_numbers import (
    HELLO,
    Numbers,
    copy_store,
    start_reader,
    stop_reader,
)

# The targets the design set, in milliseconds.
FOLD_MS = 500.0
CATCH_UP_MS = 5000.0
# How far behind the newest event the watch opens.
BEHIND = 10_000
# The first call reads the copy from disk; the later ones show the spread.
FOLD_CALLS = 5


async def _logged(store: Path) -> tuple[int, str, int]:
    # The newest position, and the session with the most events of its own
    # and its side log's together, with that count.
    connection = open_read_only(store / "state.db", 5.0)
    if isinstance(connection, Failure):
        raise SystemExit(connection.message)
    try:
        limit = load_config(SETTINGS).store.max_record_bytes
        log = SqliteEventLog(connection, UPCASTERS, limit)
        head = await log.head()
        infos = await log.sessions(None)
        if isinstance(head, Failure) or isinstance(infos, Failure):
            raise SystemExit("The copy's log could not be read.")
        side_logs = {side_log_id(info.session_id) for info in infos}
        longest, most = "", 0
        for info in infos:
            if info.session_id in side_logs:
                continue
            count = await _event_count(log, info.session_id)
            if count > most:
                longest, most = info.session_id, count
        return head, longest, most
    finally:
        connection.close()


async def _event_count(log: SqliteEventLog, session_id: str) -> int:
    own = await log.read(session_id, 0)
    side = await log.read(side_log_id(session_id), 0)
    if isinstance(own, Failure) or isinstance(side, Failure):
        raise SystemExit("A session's events could not be read on the copy.")
    return len(own) + len(side)


async def _greeted(socket: Path) -> OwnerSocketClient:
    link = OwnerSocketClient(socket)
    if not isinstance(await link.hello(HELLO), LinkHelloReturns):
        await link.close()
        raise SystemExit("The reader did not answer the hello.")
    return link


async def fold_times(socket: Path, session_id: str) -> list[float]:
    """Time `session.get` for one session through the reader, in milliseconds."""
    link = await _greeted(socket)
    times: list[float] = []
    try:
        for _ in range(FOLD_CALLS):
            start = time.perf_counter()
            found = await link.read("session.get", {"session": session_id})
            times.append((time.perf_counter() - start) * 1000)
            if isinstance(found, Refusal):
                raise SystemExit(f"session.get was refused: {found.reason}")
    finally:
        await link.close()
    return times


async def catch_up(socket: Path, after_pos: int) -> tuple[float, int]:
    """Open a watch after `after_pos`; give the time to catch up, and the messages."""
    link = await _greeted(socket)
    try:
        start = time.perf_counter()
        watch = await link.watch(after_pos)
        if isinstance(watch, Refusal):
            raise SystemExit(f"The watch was refused: {watch.reason}")
        messages = 0
        while not isinstance(message := await watch.stream.next(), WatchCaughtUpParams):
            if message is None:
                raise SystemExit("The watch ended before it caught up.")
            messages += 1
        took = (time.perf_counter() - start) * 1000
        await watch.stream.close()
        return took, messages
    finally:
        await link.close()


async def _on_the_reader(
    socket: Path, logged: tuple[int, str, int], numbers: Numbers
) -> None:
    head, longest, most = logged
    if not longest:
        numbers.fail("the copy holds no session to fold")
        return
    times = await fold_times(socket, longest)
    numbers.say(
        f"Folding the longest session ({most} events): first {times[0]:.1f} ms,"
        f" slowest {max(times):.1f} ms, of {len(times)} calls."
    )
    if max(times) > FOLD_MS:
        numbers.too_slow(f"folding the longest session is over {FOLD_MS:.0f} ms")
    after_pos = max(0, head - BEHIND)
    took, messages = await catch_up(socket, after_pos)
    numbers.say(
        f"A watch {head - after_pos} events behind caught up in {took:.0f} ms,"
        f" with {messages} messages of changes."
    )
    if head - after_pos < BEHIND:
        numbers.say(f"The store holds fewer than {BEHIND} events: all were caught up.")
    if took > CATCH_UP_MS:
        numbers.too_slow(f"catching up is over {CATCH_UP_MS:.0f} ms")


def measure(source: Path, root: Path) -> Numbers:
    """Run both measurements on a copy of the store at `source`, made in `root`."""
    numbers = Numbers([], [], [])
    own = own_settings(root)
    copy_store(source, own.store)
    logged = asyncio.run(_logged(own.store))
    socket = root / "r.sock"
    reader = start_reader(own.settings, socket)
    try:
        asyncio.run(_on_the_reader(socket, logged, numbers))
    finally:
        code = stop_reader(reader)
    if code != 0:
        numbers.fail(f"the reader ended with {code}")
    return numbers


def main() -> int:
    """Measure on a copy of your store, or of `--store`; 0 when both passed."""
    parser = argparse.ArgumentParser(description="Time folds and a watch's catch up.")
    parser.add_argument("--store", type=Path, help="the store to copy, if not yours")
    args = parser.parse_args()
    source = args.store or Path(load_config(SETTINGS).store.dir).expanduser()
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
