"""The capability `usage`: what each day spent and started, and your limits.

`usage.set_limits` writes your limits into the settings file's `[service]`
table and puts them in the holders that the day's tally and the next turn of
a session read, so they hold at once with no restart. They are your own
settings and no part of a stored config: going back to an earlier one never
changes them. By default there are none.

The limits are an end state, so setting them as they are writes nothing.
Killed after the file and before the holders, the next start reads the file.

Expected failures, and what each becomes:
- a count of days out of range: `bad_request`;
- a limit the settings would refuse, or a settings file that does not read:
  `bad_setting`.
Any other failure of a store is a fault.
"""

import asyncio
import tomllib
from collections import Counter
from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfo

from lamplighter.adapters import TomlPlain, TomlTable, replace_flushed, with_table
from lamplighter.app.config import MOST_COUNTS, MOST_DOLLARS
from lamplighter.app.config_record import Draft
from lamplighter.app.draft_in_use import VersionNow, version_now
from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.chat_use import usage_answer, usage_chat
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.recent_sessions import sessions_since
from lamplighter.app.link.wire_usage import UsageParts
from lamplighter.app.model_settings import read_model_behaviour
from lamplighter.core import DayCaps, RunLimits
from lamplighter.core.day_tally import next_midnight
from lamplighter.core.link.day_costs import DayCosts
from lamplighter.core.link.moved_up import moves_up_by_reason
from lamplighter.ports import Failure, JsonObject
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    DayUse,
    UsageGetParams,
    UsageGetReturns,
    UsageLimits,
    UsageSetLimitsParams,
    UsageSetLimitsReturns,
)

DEFAULT_DAYS = 7
MOST_DAYS = 366
_SERVICE = ("service",)
_MILLIONTHS = 1_000_000


async def usage_get(
    context: LinkContext, params: UsageGetParams
) -> UsageGetReturns | Refusal | Failure:
    """Give today, each day's cost back from today, and your limits."""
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
        limits=_limits_now(parts),
        move_ups=dict(moves),
        at_pos=at_pos,
    )


async def usage_set_limits(
    context: LinkContext, params: UsageSetLimitsParams, client: str
) -> Plan | Refusal | Failure:
    """Plan writing your limits, each taken up at once. One left out is no limit."""
    del client
    limits = params.limits
    refused = _refused(limits)
    if refused is not None:
        return refused
    parts = context.own.get(UsageParts)
    settings = version_stores(context).settings
    # Only what you changed is written: a limit you edited by hand, which
    # waits for a restart, is not put back as the holders have it.
    held = _file_keys(_limits_now(parts))
    changed = {k: v for k, v in _file_keys(limits).items() if v != held[k]}

    async def write() -> object:
        if changed:
            written = await asyncio.to_thread(_write_service, settings, changed)
            if written is not None:
                return written
        # The file first: a kill before these lines leaves the file, which
        # the next start reads into the holders.
        parts.caps.put(DayCaps(limits.day_cost, limits.day_runs))
        parts.run_limits.put(
            RunLimits(
                steps=limits.run_steps,
                seconds=limits.run_seconds,
                micro_dollars=limits.run_cost,
            )
        )
        context.signals.status_changed()
        return UsageSetLimitsReturns(at_pos=0)

    return Plan(way=Written(write), state="")


def _limits_now(parts: UsageParts) -> UsageLimits:
    day, run = parts.caps.get(), parts.run_limits.get()
    return UsageLimits(
        day_cost=day.micro_dollars,
        day_runs=day.runs,
        run_cost=run.micro_dollars,
        run_seconds=run.seconds,
        run_steps=run.steps,
    )


def _file_keys(limits: UsageLimits) -> dict[str, TomlPlain | None]:
    # Each limit under its key in the settings file, None for no limit.
    return {
        "daily_dollars": _dollars(limits.day_cost),
        "daily_runs": limits.day_runs,
        "run_dollars": _dollars(limits.run_cost),
        "run_seconds": limits.run_seconds,
        "run_steps": limits.run_steps,
    }


def _dollars(micro_dollars: int | None) -> float | None:
    return None if micro_dollars is None else micro_dollars / _MILLIONTHS


def _refused(limits: UsageLimits) -> Refusal | None:
    # The bounds the settings file is held to, in the words of the page.
    most = MOST_DOLLARS * _MILLIONTHS
    for cost in (limits.day_cost, limits.run_cost):
        if cost is not None and not 0 < cost <= most:
            return refusal(
                "bad_setting",
                f"A limit on spend must be above $0 and at most ${MOST_DOLLARS:,}.",
            )
    keys = _file_keys(limits)
    for name, highest in MOST_COUNTS.items():
        count = keys[name]
        if isinstance(count, int) and not 1 <= count <= highest:
            what = name.replace("_", " ")
            return refusal(
                "bad_setting", f"A limit on {what} must be from 1 to {highest:,}."
            )
    return None


def _write_service(
    settings: Path, changed: Mapping[str, TomlPlain | None]
) -> Refusal | Failure | None:
    # Read just before the write, so a hand edit of another key in the table
    # stays. A changed key that is None is taken out.
    try:
        text = settings.read_text(encoding="utf-8")
    except OSError as error:
        return _drive_failure(error)
    table = _service_table(text)
    if table is None:
        return refusal(
            "bad_setting", "Your settings file does not read, so nothing changed."
        )
    after = {k: v for k, v in {**table, **changed}.items() if v is not None}
    written = with_table(text, _SERVICE, after)
    if isinstance(written, Failure):
        return refusal(
            "bad_setting", f"Your settings file could not be changed: {written.message}"
        )
    try:
        replace_flushed(settings, written.encode("utf-8"))
    except OSError as error:
        return _drive_failure(error)
    return None


def _service_table(text: str) -> TomlTable | None:
    # The table, or None for a file that does not read as TOML.
    try:
        found = tomllib.loads(text).get("service", {})
    except tomllib.TOMLDecodeError:
        return None
    return cast(TomlTable, found) if isinstance(found, dict) else None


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


def _drive_failure(error: OSError) -> Failure:
    return Failure(
        kind="unavailable",
        effect="unknown",
        message=f"The settings file could not be written: {error.strerror}.",
        source="settings",
    )


READS: Mapping[str, ReadHandler] = {
    "usage.get": usage_get,
    "usage.chat": usage_chat,
    "usage.answer": usage_answer,
}

ACTS: Mapping[str, ActRow] = {"usage.set_limits": ActRow(handler=usage_set_limits)}
