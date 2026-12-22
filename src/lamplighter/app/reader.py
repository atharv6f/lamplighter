"""The reader: the owner link on a store no service runs on, to read only.

While the service is down, the app can still show past sessions. It starts
`lamplighter reader --socket <path>`, which opens the store read-only and
answers on that socket with the owner link's protocol, as the role
`reader`. Every read of saved data answers. What only a running service
knows gives its empty form: the status's state is `not_running`, and no
session is worked on or asks. Every act is refused with `read_only_reader`
before its call is looked up, so nothing reaches a store's write.

No byte the service saved changes. When no process has the store open,
SQLite itself makes its two side files beside the database, as it does
for any reader of a database in WAL mode: the log of writes, left empty,
and the index of it that readers share.

The reader starts no feed, no hub and no lane, so a watch reads the saved
changes, says it caught up, and then hears nothing more. It does not start
while another process holds the store's lock, and it never takes the lock
itself, so the service can start beside it; the app then closes it.

It prints one line of JSON for the app: `ok` with its socket's path once
it takes connections, or why it could not start. It ends when its
standard input closes, as when the app that started it quits, or at a
stop signal, and removes its socket.
"""

import asyncio
import dataclasses
import fcntl
import os
import signal
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TextIO

from lamplighter.adapters.owner_socket_server import OwnerSocketServer
from lamplighter.app.config_record import DraftReader
from lamplighter.app.json_line import failed, worked
from lamplighter.app.link import (
    ATTENTION,
    MARKS,
    Feed,
    FeedParts,
    HelloFacts,
    LinkContext,
    LinkService,
    LinkStores,
    LongWork,
    OwnParts,
    SignalHub,
    listed_capabilities,
)
from lamplighter.app.link.settings_parts import SettingsParts
from lamplighter.app.owner import Owner, day_zone, zone_in_use
from lamplighter.core import (
    PROOFS_WITHOUT_A_KEY,
    DailyCaps,
    JobSessions,
    ReplyPlaces,
    StatusFacts,
    Wake,
    day_caps,
    results_waiting,
)
from lamplighter.core.held import Held
from lamplighter.core.link import (
    Outside,
    ServiceNow,
    is_waiting,
    outside_of,
    status_record,
)
from lamplighter.ports import (
    Clock,
    Event,
    Failure,
    Inbox,
    Outbox,
)
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_records import OwnerFacts, Status

# Why the reader did not start, as its line of JSON names it.
STORE_IN_USE = "store_in_use"
STORE_UNREADABLE = "store_unreadable"
SOCKET_FAILED = "socket_failed"
STORE_IN_USE_TEXT = (
    "Another lamplighter process has the store open: the service, a chat or a"
    " check. While the service runs, read from its own socket."
)
_STOP_SIGNALS = (signal.SIGTERM, signal.SIGINT)


@dataclass(frozen=True)
class ReaderFacts:
    """What the reader says of itself and of you, beside the stores.

    `owner` is the owner file as the reader read it at its start.
    `daily_dollars` and `daily_runs` are the day's caps the settings give,
    which the status shows beside the day's use. `code_revision` is the
    code the reader runs, and `other_version` the sentence a client of
    another version is refused with. `versions` gives what the settings
    page shows of your draft and of the version in use. `log` is where the
    service of the same instance writes its log, which the status names.
    """

    owner: Owner
    daily_dollars: float
    daily_runs: int
    code_revision: str
    other_version: str
    trace_setting: str
    log: str
    versions: Callable[[DraftReader], Awaitable[JsonValue | Failure]]


def service_holds(store: Path) -> bool:
    """Say whether a process holds the store's lock now: the service, or a chat.

    The lock is only tried, and let go at once, so the reader never keeps
    a service from starting. A store with no lock file has never been used.
    """
    try:
        held = os.open(store / "lock", os.O_RDONLY)
    except FileNotFoundError:
        return False
    try:
        fcntl.flock(held, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(held)
    return False


async def reader_link(
    stores: LinkStores, facts: ReaderFacts, clock: Clock, own: OwnParts
) -> LinkService | Failure:
    """Build the link the reader serves, on the store as it is now.

    It offers what the service lists, so every read answers as the
    service's would, and it has no act runner, so every act is refused.
    `own` holds the parts the capabilities' wires gave for the reader.
    """
    place = await stores.log.head()
    if isinstance(place, Failure):
        return place
    owner = facts.owner
    places = ReplyPlaces(stores.log, JobSessions(stores.jobs))
    signals = SignalHub()
    caps = DailyCaps(
        stores.log,
        clock,
        Held(day_caps(facts.daily_dollars, facts.daily_runs)),
        lambda: day_zone(owner),
    )
    feed = Feed(
        FeedParts(
            log=stores.log,
            wake=Wake(),
            clock=clock,
            outside=lambda session_id, own: _outside(places, session_id, own),
            service_now=lambda: _service_now(stores.inbox),
            folded=lambda: None,
        ),
        place,
    )
    started = clock.now()
    context = LinkContext(
        log=stores.log,
        status=lambda: reader_status(
            _StatusParts(caps, stores.outbox, places, clock, started, owner, facts.log)
        ),
        inbox=stores.inbox,
        feed=feed,
        signals=signals,
        ahead=lambda: {},
        outbox=stores.outbox,
        places=places,
        clock=clock,
        settings=SettingsParts(
            held=Held(owner),
            write=_never_written,
            trace_setting=facts.trace_setting,
            viewer_up=_viewer_down,
            restart_viewer=None,
            versions=facts.versions,
        ),
        operations=LongWork(stores.operations, clock, signals),
        default_mode=lambda: owner.default_mode,
        marks=MARKS,
        attention=ATTENTION,
        own=own,
    )
    hello = HelloFacts(
        role="reader",
        code_revision=facts.code_revision,
        owner=lambda: OwnerFacts(
            zone=owner.zone, phone_paired=owner.telegram_user_id is not None
        ),
        other_version=facts.other_version,
    )
    return LinkService(context, hello, listed_capabilities(), None)


@dataclass(frozen=True)
class _StatusParts:
    caps: DailyCaps
    outbox: Outbox
    places: ReplyPlaces
    clock: Clock
    started: datetime
    owner: Owner
    log: str


async def reader_status(parts: _StatusParts) -> Status | Failure:
    """Give the status as the reader knows it: the day's use, and nothing live.

    The state is `not_running`, and `up_since` is when the reader started.
    No session is worked on and none asks,
    since only a running service knows that, and the phone, the heartbeat
    and the programs beside the service are given as not set up.
    """
    used = await parts.caps.used()
    if isinstance(used, Failure):
        return used
    waiting = await results_waiting(parts.outbox, parts.places)
    if isinstance(waiting, Failure):
        return waiting
    cap_micro_dollars, cap_runs = parts.caps.caps
    facts = StatusFacts(
        now=parts.clock.now(),
        zone=zone_in_use(parts.owner),
        safe_mode=False,
        up_since=parts.started,
        working=(),
        asking=(),
        spent_micro_dollars=used.micro_dollars,
        cap_micro_dollars=cap_micro_dollars,
        counted_day=used.day,
        counted_zone=used.zone,
        runs=used.runs,
        cap_runs=cap_runs,
        unpriced_calls=used.unpriced,
        telegram_set_up=False,
        telegram_stopped=None,
        telegram_taken_since=None,
        from_others=0,
        heartbeat_set_up=False,
        last_ping=None,
        health=(),
        unused_copies=None,
    )
    keep_here = parts.owner.keep_here
    record = status_record(facts, False, results_waiting=waiting, keep_here=keep_here)
    return dataclasses.replace(record, state="not_running", log=parts.log)


async def _outside(
    places: ReplyPlaces, session_id: str, own: Sequence[Event]
) -> Outside | Failure:
    channel = await places.channel_of(session_id)
    if isinstance(channel, Failure):
        return channel
    return outside_of(own, channel)


async def _service_now(inbox: Inbox) -> ServiceNow | Failure:
    # A message the service saved and no run took is still waiting: the
    # service takes it at its next start.
    pending = await inbox.pending()
    if isinstance(pending, Failure):
        return pending
    waiting = frozenset(
        entry.inbound.conversation for entry in pending if is_waiting(entry)
    )
    return ServiceNow(
        safe=False, waiting=waiting, carried=frozenset(), proofs=PROOFS_WITHOUT_A_KEY
    )


def _never_written(owner: Owner) -> Failure | None:
    # The reader refuses every act, so no setting is ever written.
    raise AssertionError(f"the reader was asked to write {owner}")


async def _viewer_down() -> bool:
    # The trace viewer runs beside the service, which is not running.
    return False


async def serve_reader(
    socket: OwnerSocketServer, path: Path, out: TextIO, ended: Awaitable[None]
) -> int:
    """Take connections at `path` until `ended` or a stop signal; give the exit code.

    The line of JSON on `out` says the socket is open, or why it is not.
    """
    loop = asyncio.get_running_loop()
    stopping = asyncio.Event()
    # The socket file is there before the line says the socket is open, and
    # a client that sees either may stop the reader at once. So a stop
    # signal is heard from before the socket opens. Else it could end the
    # reader before it cleans up, and leave the socket file behind. It is
    # heard until the socket is closed, so a second stop cannot cut that
    # short either.
    for signal_number in _STOP_SIGNALS:
        loop.add_signal_handler(signal_number, stopping.set)
    try:
        return await _serve_until_stopped(socket, path, out, ended, stopping)
    finally:
        for signal_number in _STOP_SIGNALS:
            loop.remove_signal_handler(signal_number)


async def _serve_until_stopped(
    socket: OwnerSocketServer,
    path: Path,
    out: TextIO,
    ended: Awaitable[None],
    stopping: asyncio.Event,
) -> int:
    opened = await socket.open()
    if opened is not None:
        out.write(failed(SOCKET_FAILED, opened.message))
        return 1
    out.write(worked({"socket": str(path)}))
    out.flush()
    waits = (asyncio.ensure_future(ended), asyncio.ensure_future(stopping.wait()))
    try:
        await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for wait in waits:
            wait.cancel()
        await socket.close()
    return 0


async def input_closed(fd: int) -> None:
    """Return once the input at `fd` is closed; what is read before is let go.

    The app keeps the reader's standard input open while it uses the
    reader, so the reader ends with the app however the app ends.
    """
    loop = asyncio.get_running_loop()
    closed = loop.create_future()

    def readable() -> None:
        if not os.read(fd, 4096) and not closed.done():
            closed.set_result(None)

    loop.add_reader(fd, readable)
    try:
        await closed
    finally:
        loop.remove_reader(fd)
