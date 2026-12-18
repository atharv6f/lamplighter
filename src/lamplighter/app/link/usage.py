"""The capability `usage`: what each day spent and started, and the caps and limits.

`usage.set_caps` writes the day's caps into the settings file's `[service]`
table and puts them in the holder the day's tally reads, so the next run
is held to them with no restart. The limits of a run are the `[run]`
table, a part of the version in use: a change of them puts your whole
draft in use, as every act on a part of the version in use does
(`draft_act.py`).

The caps are an end state: setting them as they are asks for no yes and
writes the same values again. Killed after the file and before the
holder, the next start reads the file.

Expected failures, and what each becomes:
- a count of days out of range: `bad_request`;
- a cap or limit the settings would refuse, a settings file that does not
  read, or limits to change while your draft does not load: `bad_setting`.
Any other failure of a store is a fault.
"""

import asyncio
import dataclasses
import hashlib
import tomllib
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfo

from lamplighter.adapters import TomlPlain, TomlTable, replace_flushed, with_table
from lamplighter.app.coding_parts import CodingBuild
from lamplighter.app.config_record import Draft, refused_config
from lamplighter.app.draft_in_use import VersionNow, version_now
from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.draft_act import DraftChange, draft_plan
from lamplighter.app.link.recent_sessions import sessions_since
from lamplighter.app.link.wire_usage import UsageParts
from lamplighter.app.model_settings import read_model_behaviour
from lamplighter.core import DayCaps, Held, NoCoding
from lamplighter.core.day_tally import next_midnight
from lamplighter.core.link import marked
from lamplighter.core.link.confirm_level import Difference
from lamplighter.core.link.day_costs import DayCosts
from lamplighter.core.link.levels_usage import DAY_COST, DAY_RUNS
from lamplighter.core.link.moved_up import moves_up_by_reason
from lamplighter.ports import Failure, JsonObject, canonical_json
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    DayUse,
    MarkedText,
    RunLimits,
    UsageGetParams,
    UsageGetReturns,
    UsageSetCapsParams,
    UsageSetCapsReturns,
)

DEFAULT_DAYS = 7
MOST_DAYS = 366
# The bounds the settings hold the day's caps to (`app/config.py`).
_MOST_MICRO_DOLLARS = 100_000_000
_MOST_RUNS = 10_000
_SERVICE = ("service",)
_RUN = ("run",)
# Each limit of a run, by its key in the `[run]` table.
_LIMIT_KEYS = ("max_steps", "max_seconds", "max_tokens", "max_micro_dollars")


async def usage_get(
    context: LinkContext, params: UsageGetParams
) -> UsageGetReturns | Refusal | Failure:
    """Give today against the caps, each day's cost back from today, and the limits."""
    count = DEFAULT_DAYS if params.days is None else params.days
    if not 1 <= count <= MOST_DAYS:
        return refusal("bad_request", f"days: must be from 1 to {MOST_DAYS}.")
    # The place is read first: what is read after it is at least as new.
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    parts = context.own.get(UsageParts)
    used = await parts.tally.used()
    if isinstance(used, Failure):
        return used
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    record = _record_in_force(now)
    if isinstance(record, Refusal):
        return record
    zone = ZoneInfo(used.zone)
    days = _days_back(used.day, count)
    # The first moment of the oldest day: the midnight after the day before.
    since = next_midnight(_day_before(days[-1]), zone)
    sessions = await sessions_since(context.log, since)
    if isinstance(sessions, Failure):
        return sessions
    costs = DayCosts(days, zone)
    moves: Counter[str] = Counter()
    paid = _paid(record)
    for events in sessions:
        costs.add(events)
        moves.update(moves_up_by_reason(events, since, paid))
    caps = parts.caps.get()
    return UsageGetReturns(
        today=DayUse(
            day=used.day,
            resets_at=next_midnight(used.day, zone),
            spent=used.micro_dollars,
            cap=caps.micro_dollars,
            unpriced_calls=used.unpriced,
            runs=used.runs,
            cap_runs=caps.runs,
        ),
        days=costs.costs(),
        run_limits=_limits_of(record),
        coding_limits=_coding_limits(parts.coding()),
        move_ups=dict(moves),
        at_pos=at_pos,
    )


async def usage_set_caps(
    context: LinkContext, params: UsageSetCapsParams, client: str
) -> Plan | Refusal | Failure:
    """Plan writing the day's caps and the limits of a run, each taken up at once."""
    del client
    parts = context.own.get(UsageParts)
    stores = version_stores(context)
    held = parts.caps.get()
    caps = DayCaps(
        held.micro_dollars if params.day_cost is None else params.day_cost,
        held.runs if params.day_runs is None else params.day_runs,
    )
    refused = _refused_caps(caps)
    if refused is not None:
        return refused
    in_file = await asyncio.to_thread(_file_caps, stores.settings)
    if isinstance(in_file, Refusal):
        return in_file
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    write_caps = _caps_write(context, stores.settings, parts.caps, caps, params)
    lines = _cap_lines(held, caps)
    differences = _cap_differences(held, caps)
    limits = params.run_limits
    if limits is None or _limits_in_force(now, limits):

        async def caps_only() -> object:
            written = await write_caps()
            return UsageSetCapsReturns(at_pos=0) if written is None else written

        return Plan(
            way=Written(caps_only),
            state=_caps_mark(held, in_file),
            shown=None,
            differences=differences,
            facts={},
            statement=lines,
        )
    changes = _CapChanges(write_caps, lines, differences, _caps_mark(held, in_file))
    return _limits_plan(context, now, limits, changes)


@dataclass(frozen=True)
class _CapChanges:
    # What a change of the caps adds to a change of the limits.
    write: Callable[[], Awaitable[Refusal | Failure | None]]
    lines: tuple[MarkedText, ...]
    differences: tuple[Difference, ...]
    mark: str


def _limits_plan(
    context: LinkContext, now: VersionNow, limits: RunLimits, caps: _CapChanges
) -> Plan | Refusal:
    # New limits change your draft and put it in use whole; the caps are
    # written into the same file first.
    draft = now.draft
    if isinstance(draft, str):
        return refusal(
            "bad_setting", f"Your draft does not load, so nothing changed: {draft}"
        )
    after = _with_limits(draft.record, limits)
    refused_after = refused_config(after)
    if refused_after is not None:
        return refusal(
            "bad_setting", f"These limits are refused: {refused_after.message}"
        )
    settings = version_stores(context).settings

    async def write() -> Refusal | Failure | None:
        written = await asyncio.to_thread(
            _write_table, settings, _RUN, _limit_keys(limits)
        )
        if written is not None:
            return written
        return await caps.write()

    change = DraftChange(
        after=after,
        write=write,
        result=UsageSetCapsReturns(at_pos=0),
        lines=(*caps.lines, _line(_limits_line(limits))),
    )
    plan = draft_plan(context, now, draft, None, change)
    # A yes is for the caps as they were shown too, not only the draft.
    both = canonical_json([plan.state, caps.mark])
    return dataclasses.replace(
        plan,
        state=hashlib.sha256(both.encode("utf-8")).hexdigest(),
        differences=(*plan.differences, *caps.differences),
    )


def _caps_write(
    context: LinkContext,
    settings: Path,
    holder: Held[DayCaps],
    caps: DayCaps,
    params: UsageSetCapsParams,
) -> Callable[[], Awaitable[Refusal | Failure | None]]:
    # Only the caps you set are written: a cap you edited by hand, which
    # waits for a restart, is not put back as the holder has it.
    keys: dict[str, TomlPlain] = {}
    if params.day_cost is not None:
        keys["daily_dollars"] = caps.micro_dollars / 1_000_000
    if params.day_runs is not None:
        keys["daily_runs"] = caps.runs

    async def write() -> Refusal | Failure | None:
        written = await asyncio.to_thread(_write_table, settings, _SERVICE, keys)
        if written is not None:
            return written
        # The file first: a kill before this line leaves the file, which
        # the next start reads into the holder.
        holder.put(caps)
        context.signals.status_changed()
        return None

    return write


def _write_table(
    settings: Path, where: tuple[str, ...], keys: TomlTable
) -> Refusal | Failure | None:
    # Read again just before the write, so a hand edit of another key in
    # the table stays: only `keys` are set.
    try:
        text = settings.read_text(encoding="utf-8")
    except OSError as error:
        return _drive_failure(error)
    table = _table(text, where)
    if table is None:
        return refusal(
            "bad_setting", "Your settings file does not read, so nothing changed."
        )
    changed = with_table(text, where, {**table, **keys})
    if isinstance(changed, Failure):
        return refusal(
            "bad_setting", f"Your settings file could not be changed: {changed.message}"
        )
    try:
        replace_flushed(settings, changed.encode("utf-8"))
    except OSError as error:
        return _drive_failure(error)
    return None


def _table(text: str, where: tuple[str, ...]) -> TomlTable | None:
    # The table, or None for a file that does not read as TOML.
    try:
        found: object = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None
    for key in where:
        if not isinstance(found, dict):
            return None
        found = cast(dict[str, object], found).get(key, {})
    if not isinstance(found, dict):
        return None
    return cast(TomlTable, found)


def _file_caps(settings: Path) -> DayCaps | Refusal:
    try:
        text = settings.read_text(encoding="utf-8")
    except OSError:
        return refusal("bad_setting", "Your settings file could not be read.")
    table = _table(text, _SERVICE)
    if table is None:
        return refusal(
            "bad_setting", "Your settings file does not read, so nothing changed."
        )
    dollars, runs = table.get("daily_dollars"), table.get("daily_runs")
    if not isinstance(dollars, int | float) or not isinstance(runs, int):
        return refusal("bad_setting", "Your settings file has no day's caps to change.")
    return DayCaps(round(dollars * 1_000_000), runs)


def _refused_caps(caps: DayCaps) -> Refusal | None:
    if not 0 < caps.micro_dollars <= _MOST_MICRO_DOLLARS:
        return refusal(
            "bad_setting", "The day's cap must be above $0 and at most $100."
        )
    if not 1 <= caps.runs <= _MOST_RUNS:
        return refusal("bad_setting", "The day's cap on runs must be from 1 to 10,000.")
    return None


def _cap_differences(held: DayCaps, caps: DayCaps) -> tuple[Difference, ...]:
    found: list[Difference] = []
    if caps.micro_dollars != held.micro_dollars:
        found.append(Difference(DAY_COST, held.micro_dollars, caps.micro_dollars))
    if caps.runs != held.runs:
        found.append(Difference(DAY_RUNS, held.runs, caps.runs))
    return tuple(found)


def _cap_lines(held: DayCaps, caps: DayCaps) -> tuple[MarkedText, ...]:
    lines: list[MarkedText] = []
    if caps.micro_dollars != held.micro_dollars:
        lines.append(
            _line(
                f"The day's cap goes from {_dollars(held.micro_dollars)}"
                f" to {_dollars(caps.micro_dollars)}."
            )
        )
    if caps.runs != held.runs:
        lines.append(
            _line(f"The day's cap on runs goes from {held.runs} to {caps.runs}.")
        )
    return tuple(lines)


def _limits_line(limits: RunLimits) -> str:
    return (
        f"A run may take {limits.steps} model calls, {limits.seconds} seconds,"
        f" {limits.tokens} tokens and {_dollars(limits.cost)}."
    )


def _dollars(micro_dollars: int) -> str:
    return f"${micro_dollars / 1_000_000:,.2f}"


def _caps_mark(held: DayCaps, in_file: DayCaps) -> str:
    both = canonical_json(
        [[held.micro_dollars, held.runs], [in_file.micro_dollars, in_file.runs]]
    )
    return hashlib.sha256(both.encode("utf-8")).hexdigest()


def _limits_in_force(now: VersionNow, limits: RunLimits) -> bool:
    # Limits already in use, and in your draft as they are, change nothing.
    active = now.active
    draft = now.draft
    if active is None or not isinstance(draft, Draft):
        return False
    return _limits_of(active) == limits == _limits_of(draft.record)


def _with_limits(record: JsonObject, limits: RunLimits) -> JsonObject:
    settings = cast(JsonObject, record["settings"])
    run = cast(JsonObject, settings["run"])
    return {
        **record,
        "settings": {**settings, "run": {**run, **_limit_keys(limits)}},
    }


def _limit_keys(limits: RunLimits) -> TomlTable:
    values = (limits.steps, limits.seconds, limits.tokens, limits.cost)
    return dict(zip(_LIMIT_KEYS, values, strict=True))


def _limits_of(record: JsonObject) -> RunLimits:
    run = cast(Mapping[str, int], cast(JsonObject, record["settings"])["run"])
    return RunLimits(
        steps=run["max_steps"],
        seconds=run["max_seconds"],
        tokens=run["max_tokens"],
        cost=run["max_micro_dollars"],
    )


def _coding_limits(coding: CodingBuild | NoCoding) -> RunLimits | None:
    if isinstance(coding, NoCoding):
        return None
    limits = coding.limits
    return RunLimits(
        steps=limits.max_steps,
        seconds=limits.max_seconds,
        tokens=limits.max_tokens,
        cost=limits.max_micro_dollars,
    )


def _record_in_force(now: VersionNow) -> JsonObject | Refusal:
    # Before the first config is put in use, runs follow your draft.
    if now.active is not None:
        return now.active
    if isinstance(now.draft, Draft):
        return now.draft.record
    return refusal(
        "bad_setting", f"No config is in use, and your draft does not load: {now.draft}"
    )


def _paid(record: JsonObject) -> frozenset[str]:
    settings = cast(JsonObject, record["settings"])
    entries = read_model_behaviour(settings["models"])
    return frozenset(e.name for e in entries if not e.profile.stays_on_mac)


def _days_back(today: str, count: int) -> list[str]:
    first = date.fromisoformat(today)
    return [(first - timedelta(days=back)).isoformat() for back in range(count)]


def _day_before(day: str) -> str:
    return (date.fromisoformat(day) - timedelta(days=1)).isoformat()


def _line(text: str) -> MarkedText:
    return marked(text, "harness")


def _drive_failure(error: OSError) -> Failure:
    return Failure(
        kind="unavailable",
        effect="unknown",
        message=f"The settings file could not be written: {error.strerror}.",
        source="settings",
    )


READS: Mapping[str, ReadHandler] = {"usage.get": usage_get}

ACTS: Mapping[str, ActRow] = {"usage.set_caps": ActRow(handler=usage_set_caps)}
