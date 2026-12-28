"""Prints the service's three numbers from a store, read-only.

Run it from the repo's root with `uv run python -m scripts.numbers`:

    uv run python -m scripts.numbers [--days N] [--store PATH] [--config PATH]

N is 1 to 90, 7 by default, and counts whole UTC days up to yesterday.
The store is the folder `--store` names, or else the store of the
settings file, `lamplighter.toml` by default. The store is opened
read-only, so the service may run while this reads it.

1. Idle-day cost: for each UTC day, what the model calls of runs that
   jobs and repairs started cost, summaries included. A call whose cost
   is not known makes the day's sum "at least". A day with no message
   from you and no run of yours going on is named apart: on such a day
   the sum is the cost of the service left alone.
2. Time to first reply: from when a message came to the first piece of
   text of the model reply its run showed first, by the model that gave
   it. Beside it, the time to that reply being shown.
3. Delivery lag: a Telegram message's own send time to when it came,
   and a message out from when it was put in the outbox to when it was
   sent.

p50 and p95 are by nearest rank, and the largest is printed beside them.
Each config id and code revision that ran in the window is listed with
the time it began, so a number over a change of config says so.
"""

import argparse
import asyncio
import math
import sqlite3
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from lamplighter.adapters.sqlite import SqliteEventLog
from lamplighter.app.config import load_config
from lamplighter.core import UPCASTERS
from lamplighter.ports import (
    Event,
    Failure,
    Inbound,
    from_stored,
    inbound_event_id,
    out_id_for,
    read_saved_json,
)

MOST_DAYS = 90
# Far more than any one saved record, so a read is never refused.
MOST_RECORD_BYTES = 1 << 30
# The runs that no message of yours started.
UNATTENDED = ("job", "repair", "follow_up")
COSTED = ("model_response", "compaction")
UNKNOWN_MODEL = "a model no request named"
_SAVED_FORM = "%Y-%m-%dT%H:%M:%S.%fZ"


@dataclass(frozen=True, slots=True)
class Arrival:
    """One message that came in: its event id, channel and two times.

    `sent_at` is the channel's own send time, and `received_at` when the
    service took it, both in the saved time form.
    """

    event_id: str
    channel: str
    sent_at: str
    received_at: str


@dataclass(frozen=True, slots=True)
class Sending:
    """One row of the outbox: its id, when it was put in, and when it was sent."""

    out_id: str
    enqueued_at: str
    sent_at: str | None


@dataclass(frozen=True, slots=True)
class DayCost:
    """What one UTC day's unattended model calls cost, in micro-dollars.

    `known` is False when a call of that day saved no cost, so the sum is
    the least the day cost.
    """

    day: date
    micro_dollars: int
    known: bool


@dataclass(frozen=True, slots=True)
class ReplyTime:
    """For one message that started a run: the times to its first reply, in ms.

    `model` is the name of the model that gave the reply, from its request.
    `first_text_ms` is to the first piece of text of the reply, and
    `shown_ms` to that reply being sent. Either is None when the store
    cannot say: no reply, a reply with no text time, or one not yet sent.
    """

    event_id: str
    received_at: str
    model: str | None
    first_text_ms: int | None
    shown_ms: int | None


def instant(text: str) -> datetime:
    """Give the time a saved time text names."""
    return datetime.strptime(text, _SAVED_FORM).replace(tzinfo=UTC)


def ms_between(start: str, end: str) -> int:
    """Give the whole milliseconds from one saved time to another."""
    return (instant(end) - instant(start)) // timedelta(milliseconds=1)


def nearest_rank(values: Sequence[int], p: float) -> int:
    """Give the p-th percentile by nearest rank: rank ceil(p / 100 times n)."""
    if not values or not 0 < p <= 100:
        raise ValueError("nearest rank needs values and a p in (0, 100]")
    ordered = sorted(values)
    return ordered[math.ceil(p / 100 * len(ordered)) - 1]


def idle_day_costs(events: Sequence[Event], days: Sequence[date]) -> list[DayCost]:
    """Give each day's cost of the model calls of runs a job or a repair started."""
    unattended = {
        e.run_id
        for e in events
        if e.type == "run_started" and e.payload.get("trigger") in UNATTENDED
    }
    sums = {day: 0 for day in days}
    unknown: set[date] = set()
    for event in events:
        day = instant(event.at).date()
        if event.type not in COSTED or event.run_id not in unattended:
            continue
        if day not in sums:
            continue
        cost = event.payload.get("cost_micro_dollars")
        if isinstance(cost, int):
            sums[day] += cost
        else:
            unknown.add(day)
    return [DayCost(day, sums[day], day not in unknown) for day in days]


def quiet_days(
    events: Sequence[Event], arrivals: Iterable[Arrival], days: Sequence[date]
) -> list[date]:
    """Give the days with no message from you and no event of a run you started.

    A run you started is one no job or repair started. A run of yours that
    goes on past midnight makes the next day busy too.
    """
    yours = {
        e.run_id
        for e in events
        if e.type == "run_started" and e.payload.get("trigger") not in UNATTENDED
    }
    busy = {instant(a.received_at).date() for a in arrivals}
    busy |= {instant(e.at).date() for e in events if e.run_id in yours}
    return [day for day in days if day not in busy]


def configs_begun(events: Sequence[Event], first: date, last: date) -> list[str]:
    """Give each config id and code revision that ran from `first` to `last`.

    Each line says when the pair began: its first run, or `first` when it
    already ran before the window.
    """
    starts = [e for e in events if e.type == "run_started"]
    began: dict[tuple[str, str], str] = {}
    for start in starts:
        pair = _config_of(start)
        began[pair] = min(began.get(pair, start.at), start.at)
    ran = {_config_of(e) for e in starts if _on(e.at, first, last)}
    lines: list[str] = []
    for pair in sorted(ran, key=lambda p: began[p]):
        at = instant(began[pair])
        since = str(first) if at.date() < first else at.strftime("%Y-%m-%d %H:%M")
        lines.append(f"Config {pair[0]}, code {pair[1]}, from {since}")
    return lines


def _config_of(start: Event) -> tuple[str, str]:
    payload = start.payload
    return (str(payload.get("config_id")), str(payload.get("code_revision")))


def reply_times(
    events: Sequence[Event],
    arrivals: Mapping[str, Arrival],
    sendings: Mapping[str, Sending],
) -> list[ReplyTime]:
    """Give the reply times of each message that started a run in one session.

    `events` are one session's, in seq order. The reply is the run's first
    `reply_ready`, and its text comes from the `model_response` before it.
    A reply that is a notice has no text time, though it has a shown time.
    """
    found: list[ReplyTime] = []
    for start in (e for e in events if e.type == "run_started"):
        came = arrivals.get(start.cause or "")
        if came is None:
            continue
        run = [e for e in events if e.run_id == start.run_id]
        ready = next((e for e in run if e.type == "reply_ready"), None)
        if ready is None:
            found.append(ReplyTime(came.event_id, came.received_at, None, None, None))
            continue
        # A notice, such as a limit's, is the harness's text, not the model's.
        before = [
            e
            for e in run
            if ready.payload.get("kind") == "reply"
            and e.type == "model_response"
            and e.seq < ready.seq
        ]
        sent = sendings.get(out_id_for(ready.session_id, ready.seq))
        found.append(
            ReplyTime(
                came.event_id,
                came.received_at,
                _model_of(run, before[-1]) if before else None,
                _first_text_ms(before[-1], came) if before else None,
                None
                if sent is None or sent.sent_at is None
                else ms_between(came.received_at, sent.sent_at),
            )
        )
    return found


def _model_of(run: Sequence[Event], response: Event) -> str | None:
    asked = [e for e in run if e.type == "model_request" and e.seq < response.seq]
    name = asked[-1].payload.get("model_name") if asked else None
    return name if isinstance(name, str) else None


def _first_text_ms(response: Event, came: Arrival) -> int | None:
    # The text's time is the reply's end, less the call's length, plus the
    # time from the call's start to the first piece.
    first = response.payload.get("first_text_ms")
    if not isinstance(first, int) or response.duration_ms is None:
        return None
    at = instant(response.at) - timedelta(milliseconds=response.duration_ms - first)
    return (at - instant(came.received_at)) // timedelta(milliseconds=1)


def inbound_lags(arrivals: Iterable[Arrival]) -> list[int]:
    """Give each Telegram message's lag, in whole seconds, rounded down.

    Telegram gives its send time in whole seconds, so 0 means under one.
    """
    return [
        ms_between(a.sent_at, a.received_at) // 1000
        for a in arrivals
        if a.channel == "telegram"
    ]


def outbound_lags(sendings: Iterable[Sending]) -> list[int]:
    """Give each sent row's lag, from the outbox to the channel, in ms."""
    return [
        ms_between(s.enqueued_at, s.sent_at) for s in sendings if s.sent_at is not None
    ]


def spread(values: Sequence[int], show: Callable[[int], str]) -> str:
    """Give the p50, p95 and largest of the values, each as `show` writes it."""
    return (
        f"p50 {show(nearest_rank(values, 50))}, p95 {show(nearest_rank(values, 95))}"
        f", largest {show(max(values))}"
    )


def report(
    events: Mapping[str, Sequence[Event]],
    arrivals: Sequence[Arrival],
    sendings: Sequence[Sending],
    days: Sequence[date],
) -> list[str]:
    """Give the lines that print the numbers over `days`."""
    first, last = days[0], days[-1]
    every = [e for session in events.values() for e in session]
    came = [a for a in arrivals if _on(a.received_at, first, last)]
    lines = [f"Numbers for the {len(days)} UTC days {first} to {last}"]
    lines += configs_begun(every, first, last)
    # Every event, since a run that began before the window may cost or be
    # yours inside it. Both day numbers keep to the days they are given.
    lines += ["", *_cost_lines(every, came, days), ""]
    by_id = {a.event_id: a for a in came}
    rows = {s.out_id: s for s in sendings}
    times = [
        t for session in events.values() for t in reply_times(session, by_id, rows)
    ]
    lines += reply_lines(times)
    lines.append("")
    lines += _block(
        "Delivery lag, Telegram to the inbox",
        inbound_lags(came),
        ("message", "messages"),
        lambda s: f"{s} s",
    )
    out = [s for s in sendings if _on(s.enqueued_at, first, last)]
    lines += _block(
        "Delivery lag, outbox to sent", outbound_lags(out), ("row", "rows"), _seconds
    )
    return lines


def _cost_lines(
    events: Sequence[Event], came: Sequence[Arrival], days: Sequence[date]
) -> list[str]:
    costs = idle_day_costs(events, days)
    quiet = quiet_days(events, came, days)
    values = [c.micro_dollars for c in costs]
    least = "" if all(c.known for c in costs) else "at least "
    lines = [
        f"Idle-day cost, jobs and repairs per day: {least}median "
        f"{_dollars(nearest_rank(values, 50))}, largest {_dollars(max(values))}"
    ]
    for cost in costs:
        note = ", no message from you" if cost.day in quiet else ""
        lines.append(f"  {cost.day}: {_cost(cost)}{note}")
    said = [_cost(c) for c in costs if c.day in quiet]
    lines.append(
        f"Days with no message from you: {len(said)}"
        + (f", at {_listed(said)}" if said else "")
    )
    return lines


def reply_lines(times: Sequence[ReplyTime]) -> list[str]:
    """Give the lines that print the reply times: by model, then the time shown."""
    by_model: dict[str, list[ReplyTime]] = defaultdict(list)
    for time in sorted(times, key=lambda t: t.received_at):
        if time.first_text_ms is not None:
            by_model[time.model or UNKNOWN_MODEL].append(time)
    lines: list[str] = []
    for model, timed in sorted(by_model.items()):
        texts = [t.first_text_ms for t in timed if t.first_text_ms is not None]
        lines += _block(
            f"Time to first reply on {model}",
            texts,
            ("reply", "replies"),
            _seconds,
            f", first of the window {_seconds(texts[0])}",
        )
    if not by_model:
        lines.append("Time to first reply: no samples")
    untimed = sum(1 for t in times if t.first_text_ms is None)
    lines.append(f"Messages with no time to first reply: {untimed}")
    shown = [t.shown_ms for t in times if t.shown_ms is not None]
    lines += _block("Time to the reply shown", shown, ("reply", "replies"), _seconds)
    return lines


def _block(
    title: str,
    values: Sequence[int],
    noun: tuple[str, str],
    show: Callable[[int], str],
    more: str = "",
) -> list[str]:
    if not values:
        return [f"{title}: no samples"]
    counted = f"{len(values)} {noun[0] if len(values) == 1 else noun[1]}"
    return [f"{title}: {counted}", f"  {spread(values, show)}{more}"]


def _seconds(ms: int) -> str:
    return f"{ms / 1000:.1f} s"


def _dollars(micro_dollars: int) -> str:
    return f"${micro_dollars / 1_000_000:.4f}"


def _cost(cost: DayCost) -> str:
    return ("" if cost.known else "at least ") + _dollars(cost.micro_dollars)


def _listed(items: Sequence[str]) -> str:
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def _on(at: str, first: date, last: date) -> bool:
    return first <= instant(at).date() <= last


def read_store(
    folder: Path,
) -> tuple[dict[str, tuple[Event, ...]], list[Arrival], list[Sending]]:
    """Give every session's events, the inbox's arrivals and the outbox's rows."""
    # As a URI, so a `#` or `?` in the path cannot cut off `mode=ro`.
    uri = (folder / "state.db").resolve().as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True, isolation_level=None)
    try:
        events = asyncio.run(_events(connection))
        inbox = connection.execute("SELECT inbound FROM inbox ORDER BY inbox_id")
        arrivals = [
            _arrival(from_stored(Inbound, read_saved_json(t))) for (t,) in inbox
        ]
        outbox = connection.execute(
            "SELECT out_id, enqueued_at, sent_at FROM outbox ORDER BY outbox_id"
        )
        sendings = [Sending(*row) for row in outbox]
    finally:
        connection.close()
    return events, arrivals, sendings


async def _events(connection: sqlite3.Connection) -> dict[str, tuple[Event, ...]]:
    log = SqliteEventLog(connection, UPCASTERS, MOST_RECORD_BYTES)
    sessions = await log.sessions(None)
    if isinstance(sessions, Failure):
        raise SystemExit(f"The store could not be read: {sessions.message}")
    found: dict[str, tuple[Event, ...]] = {}
    for info in sessions:
        events = await log.read(info.session_id, 0)
        if isinstance(events, Failure):
            raise SystemExit(f"The store could not be read: {events.message}")
        found[info.session_id] = events
    return found


def _arrival(inbound: Inbound) -> Arrival:
    return Arrival(
        inbound_event_id(inbound.channel, inbound.native_id),
        inbound.channel,
        inbound.sent_at,
        inbound.received_at,
    )


def last_days(today: date, count: int) -> list[date]:
    """Give the `count` whole days before `today`, oldest first."""
    return [today - timedelta(days=back) for back in range(count, 0, -1)]


def main(arguments: list[str]) -> int:
    """Print the numbers of the store the arguments name."""
    parser = argparse.ArgumentParser(prog="python -m scripts.numbers")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--config", type=Path, default=Path("lamplighter.toml"))
    given = parser.parse_args(arguments)
    if not 1 <= given.days <= MOST_DAYS:
        parser.error(f"--days is 1 to {MOST_DAYS}")
    folder = given.store or Path(load_config(given.config).store.dir)
    if not (folder / "state.db").is_file():
        parser.error(f"there is no store in {folder}")
    # The day is the machine's own UTC date: this script is not the product,
    # and it only ever reads.
    days = last_days(datetime.now(UTC).date(), given.days)
    print("\n".join(report(*read_store(folder), days)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
