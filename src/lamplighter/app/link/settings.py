"""The capability `settings`: you read and change your own settings.

A change writes the owner file first, forced to the drive, and then puts
the new settings where the service holds them, so each part takes it up
at its next use with no restart. A kill between the two leaves the file,
which the next start reads.
"""

import dataclasses
import hashlib
from collections.abc import Mapping

from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.settings_parts import SettingsParts
from lamplighter.app.owner import Owner, zone_of
from lamplighter.app.trace_address import viewer_port
from lamplighter.core import harness_texts
from lamplighter.core.link import Difference, marked
from lamplighter.ports import Failure, canonical_json
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    MarkedText,
    OwnerSettings,
    SettingsGetParams,
    SettingsGetReturns,
    SettingsSetParams,
    SettingsSetReturns,
)

# The ports a TCP address can name.
_LARGEST_PORT = 65_535


def settings_mark(owner: Owner) -> str:
    """Give the mark of your settings: it changes whenever any of them does."""
    kept = [
        owner.zone,
        owner.default_mode,
        owner.notices_to_phone,
        owner.trace_port,
        owner.day_follows_zone,
    ]
    return hashlib.sha256(canonical_json(kept).encode("utf-8")).hexdigest()


async def settings_get(
    context: LinkContext, params: SettingsGetParams
) -> SettingsGetReturns | Failure:
    """Give your settings now, their mark, and the place in the log read at."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    owner = context.settings.held.get()
    record = await _record(context.settings, owner)
    return SettingsGetReturns(settings=record, rev=settings_mark(owner), at_pos=at_pos)


async def settings_set(
    context: LinkContext, params: SettingsSetParams, client: str
) -> Plan | Refusal:
    """Plan the change of the settings given, each checked first.

    Settings already as asked are no change: a repeat after a kill finds
    them so, writes the same file again, and gives the same answer.
    """
    del client
    parts = context.settings
    refused = _refused(parts, params)
    if refused is not None:
        return refused
    was = parts.held.get()
    now = _changed(was, params)
    differences = _differences(parts.trace_setting, was, now)

    async def write() -> SettingsSetReturns | Failure:
        failed = parts.write(now)
        if failed is not None:
            return failed
        parts.held.put(now)
        # Started again whenever a port is given, so a repeat after a
        # kill between the put and the start moves the viewer too.
        if params.trace_port is not None and parts.restart_viewer is not None:
            await parts.restart_viewer()
        return SettingsSetReturns(settings=await _record(parts, now), at_pos=0)

    return Plan(
        way=Written(write),
        state=settings_mark(was),
        # With nothing to change, a mark from before cannot be stale.
        shown=params.rev if differences else None,
        differences=differences,
        statement=_statement(differences),
    )


def _refused(parts: SettingsParts, params: SettingsSetParams) -> Refusal | None:
    if params.zone is not None and isinstance(zone_of(params.zone), Failure):
        return refusal(
            "bad_setting", "That is not a time zone name, such as Europe/Lisbon."
        )
    if params.trace_port is None:
        return None
    if not 1 <= params.trace_port <= _LARGEST_PORT:
        return refusal("bad_setting", f"A port is from 1 to {_LARGEST_PORT}.")
    if viewer_port(parts.trace_setting, None) is None:
        return refusal(
            "bad_setting",
            "Traces go to an address off this Mac, so they have no port here.",
        )
    if parts.restart_viewer is None:
        return refusal(
            "bad_setting",
            "This instance shares your trace viewer: set its port on your own.",
        )
    return None


def _changed(owner: Owner, params: SettingsSetParams) -> Owner:
    # Only the fields given change.
    given = {
        "zone": params.zone,
        "default_mode": params.default_mode,
        "notices_to_phone": params.notices_to_phone,
        "trace_port": params.trace_port,
        "day_follows_zone": params.day_follows_zone,
    }
    return dataclasses.replace(
        owner, **{name: value for name, value in given.items() if value is not None}
    )


def _differences(trace_setting: str, was: Owner, now: Owner) -> tuple[Difference, ...]:
    # The trace port is compared as it is in force, so setting the port the
    # viewer is on already changes nothing.
    pairs = (
        ("zone", was.zone, now.zone),
        ("default_mode", was.default_mode, now.default_mode),
        ("notices_to_phone", was.notices_to_phone, now.notices_to_phone),
        (
            "trace_port",
            viewer_port(trace_setting, was.trace_port),
            viewer_port(trace_setting, now.trace_port),
        ),
        ("day_follows_zone", was.day_follows_zone, now.day_follows_zone),
    )
    return tuple(
        Difference(name, before, after)
        for name, before, after in pairs
        if before != after
    )


def _statement(differences: tuple[Difference, ...]) -> tuple[MarkedText, ...]:
    # What a challenge says, one line for each setting that changes.
    return tuple(marked(_line(each), "harness") for each in differences)


def _line(difference: Difference) -> str:
    before, after = difference.before, difference.after
    match difference.field:
        case "zone":
            assert isinstance(after, str), after
            return harness_texts.zone_change_asked(_text_or_none(before), after)
        case "default_mode":
            assert isinstance(before, str) and isinstance(after, str)
            return harness_texts.default_mode_change_asked(before, after)
        case "notices_to_phone":
            return harness_texts.phone_copies_asked(after is True)
        case "trace_port":
            assert isinstance(after, int), after
            was = before if isinstance(before, int) else None
            return harness_texts.trace_port_change_asked(was, after)
        case _:
            return harness_texts.day_turn_asked(after is True)


def _text_or_none(value: object) -> str | None:
    return value if isinstance(value, str) else None


async def _record(parts: SettingsParts, owner: Owner) -> OwnerSettings:
    # The settings as the link gives them: the trace port in force, which
    # is the settings file's when you set none, and None when traces leave
    # this Mac.
    return OwnerSettings(
        zone=owner.zone,
        default_mode=owner.default_mode,
        notices_to_phone=owner.notices_to_phone,
        trace_port=viewer_port(parts.trace_setting, owner.trace_port),
        trace_viewer_up=await parts.viewer_up(),
        day_follows_zone=owner.day_follows_zone,
    )


READS: Mapping[str, ReadHandler] = {"settings.get": settings_get}

ACTS: Mapping[str, ActRow] = {"settings.set": ActRow(handler=settings_set)}
