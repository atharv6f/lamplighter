"""Compares a model on this Mac with the model in use, by the bake-off's fixed rule.

The two are measured as `models bakeoff run` measures a candidate, on
the same capture set under the same rule row, and the rule gives the
verdict. The model in use keeps serving your work the whole time: the
tried model's server is started beside it, and stopped at the end.

Every row is written to the bench's ledger as soon as it is whole, so a
comparison cut short is asked for again and carries on from the rows
written. A measure cut short writes nothing.

Every failure ends the work as failed, with a refusal that keeps its
message, and the service goes on: a server that does not come up, or
the Mac's memory pressure reaching the rule's limit, gives
`local_model_down`; a check of the bake-off that refuses, such as the
book's check of a row, gives `bad_request`; any other failure, such as a
file that cannot be read or written, gives `service_fault`.
"""

import asyncio
import contextlib
import dataclasses
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from lamplighter.app.bakeoff import (
    append_step,
    capture_path,
    capture_set,
    empty_body,
    rule_body,
    write_capture,
)
from lamplighter.app.bakeoff_measure import (
    CandidateNotes,
    MeasureParts,
    Ready,
    candidate_body,
    measured,
    ready_on,
)
from lamplighter.app.bench_parts import ledger_rows
from lamplighter.app.compare_notes import notes_for
from lamplighter.app.compare_pair import (
    Pair,
    unshown_bytes,
    weights_bytes,
    weights_dir,
)
from lamplighter.app.comparison_record import comparison_of
from lamplighter.app.config import Config
from lamplighter.app.model_set import ModelSet
from lamplighter.app.model_settings import ModelEntry
from lamplighter.app.tried_server import StartServer
from lamplighter.bench import (
    BakeoffRule,
    bakeoff_rule_hash,
    comparison_verdict,
    read_bakeoff_rule,
)
from lamplighter.ports import (
    BakeoffBody,
    BakeoffRow,
    Clock,
    Failure,
    LedgerRow,
    owner_wire,
    to_plain,
)
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal, refusal


class Steps(Protocol):
    """How far the comparison has come, told as it goes, and its cancel flag.

    The long work's progress satisfies it.
    """

    @property
    def cancel_asked(self) -> bool:
        """Whether you asked to cancel the comparison."""
        ...

    async def step(self, done: int | None, of: int | None, line: str | None) -> None:
        """Say how far the comparison has come."""
        ...


# How to stop each server the comparison started.
type _Stops = list[Callable[[], Awaitable[None]]]

# How often the watch looks at the cancel flag and the memory pressure.
WATCH_SECONDS = 1.0


@dataclass(frozen=True)
class CompareParts:
    """What a comparison is built from, beside the bake-off's measure.

    `start` starts the tried model's server (`tried_server.py`).
    `home` is the folder `~` names in an entry's `weights_dir`.
    `memory_bytes` is the Mac's physical memory.
    """

    measure: MeasureParts
    start: StartServer
    home: Path
    memory_bytes: int


@dataclass(frozen=True, slots=True)
class _Stopped:
    # The watch stopped the comparison: the reason, or None for a cancel.
    why: str | None


async def compare(
    parts: CompareParts, pair: Pair, progress: Steps
) -> JsonValue | Refusal:
    """Run the whole comparison, and give the comparison as `model.compared` does."""
    rule = parts.measure.bakeoff.rule()
    if isinstance(rule, Failure):
        return _refusal(rule)
    stop_awake = parts.measure.keep_awake()
    try:
        ended = await _watched(
            parts, rule, progress, _compared(parts, pair, rule, progress)
        )
    finally:
        stop_awake()
    if isinstance(ended, _Stopped):
        return refusal("local_model_down", ended.why or "You cancelled it.")
    if isinstance(ended, Failure):
        return _refusal(ended)
    return ended


async def _watched[T](
    parts: CompareParts, rule: BakeoffRule, progress: Steps, work: Awaitable[T]
) -> T | _Stopped:
    # The work is cancelled at once on a cancel or a critical Mac, in the
    # middle of a request if need be: a measure cut short writes nothing.
    task = asyncio.ensure_future(work)
    clock = parts.measure.bakeoff.bench.clock
    try:
        while not task.done():
            stopped = _stop_asked(parts, rule, progress)
            if stopped is not None:
                return stopped
            await _either(task, clock)
        return task.result()
    finally:
        # Ended and waited for also when this is cancelled, so the tried
        # server is stopped before the cancel goes on.
        task.cancel()
        await asyncio.wait([task])


async def _either[T](task: "asyncio.Future[T]", clock: Clock) -> None:
    # Wakes when the work ends, or after one pause of the watch.
    pause = asyncio.ensure_future(clock.sleep(WATCH_SECONDS))
    try:
        await asyncio.wait([task, pause], return_when=asyncio.FIRST_COMPLETED)
    finally:
        pause.cancel()


def _stop_asked(
    parts: CompareParts, rule: BakeoffRule, progress: Steps
) -> _Stopped | None:
    if progress.cancel_asked:
        return _Stopped(None)
    level = parts.measure.pressure()
    if level is not None and level >= rule.pressure_limit:
        return _Stopped(
            f"The Mac's memory pressure reached level {level}, the rule's limit,"
            " so the comparison stopped and the tried model's server with it."
        )
    return None


async def _compared(
    parts: CompareParts, pair: Pair, rule: BakeoffRule, progress: Steps
) -> JsonValue | Failure:
    started: _Stops = []
    try:
        return await _steps(parts, pair, rule, progress, started)
    finally:
        for stop in started:
            await stop()


async def _steps(
    parts: CompareParts,
    pair: Pair,
    rule: BakeoffRule,
    progress: Steps,
    started: _Stops,
) -> JsonValue | Failure:
    revision = parts.measure.bakeoff.bench.revision()
    await progress.step(None, None, "Reading the bake-off's rule and capture set.")
    rows = await _rule_rows(parts, pair, rule, (pair.in_use,), "")
    if isinstance(rows, Failure):
        return rows
    missing = [e for e in (pair.in_use, pair.tried) if _row_of(rows, e) is None]
    if pair.tried in missing:
        up = await _server_up(parts, pair, started, progress)
        if up is not None:
            return up
    too_large = await _too_large(parts, pair, rows, missing, progress)
    if isinstance(too_large, Failure):
        return too_large
    if too_large:
        rows = await _counted_again(parts, pair, rule, too_large, started, progress)
        if isinstance(rows, Failure):
            return rows
    for entry in (pair.in_use, pair.tried):
        rows = await _measured_row(parts, pair, rows, entry, revision, progress)
        if isinstance(rows, Failure):
            return rows
    return await _comparison_written(parts, pair, rule, rows, revision)


async def _rule_rows(
    parts: CompareParts,
    pair: Pair,
    rule: BakeoffRule,
    counters: Sequence[ModelEntry],
    why: str,
) -> list[LedgerRow] | Failure:
    # The latest rule row is used while it is the rule in the checkout and
    # its capture set's file is there, unless `why` asks for a new one.
    bakeoff = parts.measure.bakeoff
    rows = await ledger_rows(bakeoff.bench)
    if isinstance(rows, Failure):
        return rows
    latest = _latest_rule(rows)
    if not why and latest is not None:
        same = latest.rule_hash == bakeoff_rule_hash(rule)
        if same and capture_path(bakeoff.captures(), latest.capture_set_hash).is_file():
            return rows
    built = await capture_set(
        bakeoff, pair.config, [_alone(pair.config, e) for e in counters]
    )
    if isinstance(built, Failure):
        return built
    text, summary = built
    written = write_capture(bakeoff.captures(), text, summary)
    if isinstance(written, Failure):
        return written
    replaces = "" if latest is None else latest.rule_hash
    body = rule_body(rule, summary, replaces, why or _NEW_RULE)
    added = await append_step(
        bakeoff, bakeoff.bench.ids.new_id(), body, bakeoff.bench.revision()
    )
    if added is not None:
        return added
    return await ledger_rows(bakeoff.bench)


_NEW_RULE = "A comparison of models needed a capture set on the rule in the checkout."


async def _server_up(
    parts: CompareParts,
    pair: Pair,
    started: _Stops,
    progress: Steps,
) -> Failure | None:
    if started:
        return None
    fits = await _memory_fits(parts, pair)
    if fits is not None:
        return fits
    await progress.step(None, None, f"Starting the server of {pair.tried.name}.")
    async with _models(parts, pair.config, pair.tried) as models:
        stop = await parts.start(
            pair.tried.name,
            weights_dir(pair.tried, parts.home),
            models.health[pair.tried.name],
        )
    if isinstance(stop, Failure):
        return stop
    started.append(stop)
    return None


async def _memory_fits(parts: CompareParts, pair: Pair) -> Failure | None:
    # The model in use's memory now, and the tried model's weights, which
    # are a floor under what its server will hold.
    in_use = pair.in_use.local
    assert in_use is not None, "the model in use runs on this Mac"
    reader = parts.measure.footprint(_port(in_use.base_url))
    if isinstance(reader, Failure):
        return reader
    footprint = reader()
    if footprint is None:
        return _unavailable(f"The memory of {pair.in_use.name} could not be read.")
    held = footprint + unshown_bytes(pair.in_use, parts.home)
    weights = weights_bytes(pair.tried, parts.home)
    if held + weights < parts.memory_bytes:
        return None
    return _unavailable(
        f"{pair.in_use.name} holds {held:,} bytes and the weights of"
        f" {pair.tried.name} are {weights:,} bytes, which together pass this"
        f" Mac's {parts.memory_bytes:,} bytes of memory."
    )


async def _too_large(
    parts: CompareParts,
    pair: Pair,
    rows: list[LedgerRow],
    missing: Sequence[ModelEntry],
    progress: Steps,
) -> list[str] | Failure:
    # A model with another tokenizer can count a request as more tokens, so
    # a set counted with other models may not fit one about to be measured.
    found = _ready(parts, pair, rows, pair.in_use)
    if isinstance(found, Failure):
        return found
    rule = read_bakeoff_rule(found.rule_row.rule)
    if isinstance(rule, Failure):
        return rule
    names: list[str] = []
    for entry in missing:
        await progress.step(None, None, f"Counting the requests with {entry.name}.")
        fits = await _fits(parts, pair, entry, found, rule)
        if isinstance(fits, Failure):
            return fits
        if not fits:
            names.append(entry.name)
    return names


async def _fits(
    parts: CompareParts,
    pair: Pair,
    entry: ModelEntry,
    found: Ready,
    rule: BakeoffRule,
) -> bool | Failure:
    async with _models(parts, pair.config, entry) as models:
        client = models.clients[entry.name]
        for captured in found.captured:
            count = await client.count_tokens(captured.request)
            if isinstance(count, Failure):
                return count
            if count + rule.capture_max_tokens > rule.capture_window:
                return False
    return True


async def _counted_again(
    parts: CompareParts,
    pair: Pair,
    rule: BakeoffRule,
    too_large: Sequence[str],
    started: _Stops,
    progress: Steps,
) -> list[LedgerRow] | Failure:
    up = await _server_up(parts, pair, started, progress)
    if up is not None:
        return up
    await progress.step(None, None, "Building the capture set again with both.")
    why = (
        f"The capture set had requests too large for {', '.join(too_large)}, so"
        " it was built again counted with both models of a comparison."
    )
    return await _rule_rows(parts, pair, rule, (pair.in_use, pair.tried), why)


async def _measured_row(
    parts: CompareParts,
    pair: Pair,
    rows: list[LedgerRow],
    entry: ModelEntry,
    revision: str,
    progress: Steps,
) -> list[LedgerRow] | Failure:
    if _row_of(rows, entry) is not None:
        return rows
    found = _ready(parts, pair, rows, entry)
    if isinstance(found, Failure):
        return found
    total = len(found.captured)

    async def told(judged: int) -> None:
        await progress.step(judged, total, f"Asking {entry.name}.")

    notes = notes_for(rows, entry, unshown_bytes(entry, parts.home))
    measures = await measured(parts.measure, found, notes, told)
    if isinstance(measures, Failure):
        return measures
    body = _candidate(found, notes, entry is pair.in_use)
    body = dataclasses.replace(body, criteria=to_plain(measures))
    bakeoff = parts.measure.bakeoff
    added = await append_step(bakeoff, bakeoff.bench.ids.new_id(), body, revision)
    if added is not None:
        return added
    return await ledger_rows(bakeoff.bench)


def _candidate(found: Ready, notes: CandidateNotes, shared: bool) -> BakeoffBody:
    body = dataclasses.replace(
        candidate_body(found, "candidate"),
        weights_source=notes.weights_source,
        quant=notes.quant,
        hard=notes.hard,
    )
    if not shared:
        return body
    return dataclasses.replace(
        body,
        note="Measured on the server in use, which your own work could use too.",
    )


async def _comparison_written(
    parts: CompareParts,
    pair: Pair,
    rule: BakeoffRule,
    rows: list[LedgerRow],
    revision: str,
) -> JsonValue | Failure:
    tried = _row_of(rows, pair.tried)
    in_use = _row_of(rows, pair.in_use)
    assert tried is not None and in_use is not None, "both rows are written"
    latest = _latest_rule(rows)
    assert latest is not None, "the rows are under a rule row"
    verdict = comparison_verdict(rule, tried, in_use)
    body = dataclasses.replace(
        empty_body("comparison", latest.rule_hash),
        capture_set_hash=latest.capture_set_hash,
        server=tried.server,
        server_version=tried.server_version,
        model=tried.model,
        weights_sha256=tried.weights_sha256,
        criteria={
            "against": {
                "server": in_use.server,
                "model": in_use.model,
                "weights_sha256": in_use.weights_sha256,
            },
            "verdict": verdict,
        },
    )
    bakeoff = parts.measure.bakeoff
    row_id = bakeoff.bench.ids.new_id()
    added = await append_step(bakeoff, row_id, body, revision)
    if added is not None:
        return added
    written = await ledger_rows(bakeoff.bench)
    if isinstance(written, Failure):
        return written
    return owner_wire.to_wire(comparison_of(written, row_id))


def _ready(
    parts: CompareParts, pair: Pair, rows: list[LedgerRow], entry: ModelEntry
) -> Ready | Failure:
    latest = _latest_rule(rows)
    assert latest is not None, "a rule row is written before any measure"
    return ready_on(
        parts.measure.bakeoff, rows, latest, _alone(pair.config, entry), entry
    )


def _row_of(rows: Sequence[LedgerRow], entry: ModelEntry) -> BakeoffBody | None:
    # The entry's latest candidate row under the latest rule row, measured on
    # the same server, version and weights.
    latest = _latest_rule(rows)
    local = entry.local
    if latest is None or local is None:
        return None
    named = (local.kind, local.server, entry.name, local.weights_sha256)
    under = (latest.rule_hash, latest.capture_set_hash)
    found = [
        r.body
        for r in rows
        if isinstance(r, BakeoffRow)
        and r.body.stage == "candidate"
        and (r.body.rule_hash, r.body.capture_set_hash) == under
        and (r.body.server, r.body.server_version, r.body.model, r.body.weights_sha256)
        == named
    ]
    return found[-1] if found else None


def _latest_rule(rows: Sequence[LedgerRow]) -> BakeoffBody | None:
    rules = [
        r.body for r in rows if isinstance(r, BakeoffRow) and r.body.stage == "rule"
    ]
    return rules[-1] if rules else None


@contextlib.asynccontextmanager
async def _models(
    parts: CompareParts, config: Config, entry: ModelEntry
) -> AsyncGenerator[ModelSet]:
    models = parts.measure.bakeoff.models(_alone(config, entry))
    try:
        yield models
    finally:
        await models.close()


def _alone(config: Config, entry: ModelEntry) -> Config:
    # The bake-off measures and counts with a config of one model.
    return dataclasses.replace(config, models=(entry,), routes=())


def _port(base_url: str) -> int:
    return int(base_url.rsplit(":", 1)[1])


def _refusal(failure: Failure) -> Refusal:
    if failure.kind == "unavailable":
        return refusal("local_model_down", failure.message)
    if failure.kind == "invalid_input":
        return refusal("bad_request", failure.message)
    return refusal("service_fault", failure.message)


def _unavailable(message: str) -> Failure:
    return Failure(
        kind="unavailable", effect="none", message=message, source="comparison"
    )
