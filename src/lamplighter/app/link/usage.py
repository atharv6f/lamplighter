"""The capability `usage`: what your days and chats took, and your limits.

`usage.set_limits` writes your limits into the settings file's `[service]`
table and puts them in the holders that the day's tally and the next turn of
a session read, so they hold at once with no restart. They are your own
settings and no part of a stored config: going back to an earlier one never
changes them. By default there are none.

The limits are an end state, so setting them as they are writes nothing.
Killed after the file and before the holders, the next start reads the file.

Expected failures, and what each becomes:
- a limit the settings would refuse, or a settings file that does not read:
  `bad_setting`.
Any other failure of a store is a fault.
"""

import asyncio
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import cast

from lamplighter.adapters import TomlPlain, TomlTable, with_table
from lamplighter.app.config import MOST_COUNTS, MOST_DOLLARS
from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.chat_use import usage_answer, usage_chat
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.use_view import usage_view
from lamplighter.app.link.wire_usage import UsageParts
from lamplighter.app.settings_file import replace_settings, settings_text
from lamplighter.core import DayCaps, RunLimits
from lamplighter.ports import Failure
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    UsageLimits,
    UsageLimitsParams,
    UsageLimitsReturns,
    UsageSetLimitsParams,
    UsageSetLimitsReturns,
)

_SERVICE = ("service",)
_MILLIONTHS = 1_000_000


async def usage_limits(
    context: LinkContext, params: UsageLimitsParams
) -> UsageLimitsReturns | Failure:
    """Give your limits."""
    del params
    # The place is read first: what is read after it is at least as new.
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    limits = _limits_now(context.own.get(UsageParts))
    return UsageLimitsReturns(limits=limits, at_pos=at_pos)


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
        text = settings_text(settings)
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
        replace_settings(settings, written)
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


def _drive_failure(error: OSError) -> Failure:
    return Failure(
        kind="unavailable",
        effect="unknown",
        message=f"The settings file could not be written: {error.strerror}.",
        source="settings",
    )


READS: Mapping[str, ReadHandler] = {
    "usage.limits": usage_limits,
    "usage.view": usage_view,
    "usage.chat": usage_chat,
    "usage.answer": usage_answer,
}

ACTS: Mapping[str, ActRow] = {"usage.set_limits": ActRow(handler=usage_set_limits)}
