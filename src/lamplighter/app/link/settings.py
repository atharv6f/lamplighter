"""The capability `settings`: you read and change your own settings.

A change writes the owner file first, forced to the drive, and then puts
the new settings where the service holds them, so each part takes it up
at its next use with no restart. A kill between the two leaves the file,
which the next start reads.
"""

import dataclasses
import hashlib
from collections.abc import Mapping

from lamplighter.app.config_record import DraftReader
from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.settings_parts import SettingsParts
from lamplighter.app.owner import LARGEST_PORT, Owner, zone_of
from lamplighter.app.trace_address import viewer_port
from lamplighter.core import harness_texts
from lamplighter.core.link import Difference, marked
from lamplighter.ports import Failure, canonical_json, owner_wire
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CollectionName,
    MarkedText,
    OwnerSettings,
    SettingsGetParams,
    SettingsGetReturns,
    SettingsSetParams,
    SettingsSetReturns,
)


def settings_mark(owner: Owner, versions: JsonValue) -> str:
    """Give the mark of the settings page: it changes whenever anything on it does.

    That is each of your settings, and `versions`, what the page shows of
    your draft and of the version in use.
    """
    kept = [
        owner.zone,
        owner.default_mode,
        owner.default_thinking,
        owner.default_answers,
        owner.notices_to_phone,
        owner.trace_port,
        owner.day_follows_zone,
        owner.stay_awake,
        owner.tell_questions,
        owner.tell_job_trouble,
        owner.tell_job_news,
        owner.tell_long_answers,
        owner.authentication,
        versions,
    ]
    return hashlib.sha256(canonical_json(kept).encode("utf-8")).hexdigest()


async def _mark_of(
    parts: SettingsParts, owner: Owner, read: DraftReader
) -> str | Failure:
    versions = await parts.versions(read)
    if isinstance(versions, Failure):
        return versions
    return settings_mark(owner, versions)


async def settings_get(
    context: LinkContext, params: SettingsGetParams
) -> SettingsGetReturns | Failure:
    """Give your settings now, their mark, and the place in the log read at."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    owner = context.settings.held.get()
    rev = await _mark_of(context.settings, owner, context.draft)
    if isinstance(rev, Failure):
        return rev
    record = _record(context.settings, owner, await context.settings.viewer_up())
    return SettingsGetReturns(settings=record, rev=rev, at_pos=at_pos)


async def settings_set(
    context: LinkContext, params: SettingsSetParams, client: str
) -> Plan | Refusal | Failure:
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
    state = await _mark_of(parts, was, context.draft)
    if isinstance(state, Failure):
        return state
    now = _changed(parts.trace_setting, was, params)
    differences = _differences(parts.trace_setting, was, now)

    async def write() -> SettingsSetReturns | Failure:
        failed = parts.write(now)
        if failed is not None:
            return failed
        parts.held.put(now)
        parts.changed()
        # Whether the viewer is up is asked once the act's lock is let go,
        # with the viewer started again: see `_answered`.
        return SettingsSetReturns(settings=_record(parts, now, False), at_pos=0)

    return Plan(
        way=Written(write),
        state=state,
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
    if not 1 <= params.trace_port <= LARGEST_PORT:
        return refusal("bad_setting", f"A port is from 1 to {LARGEST_PORT}.")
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


def _changed(trace_setting: str, owner: Owner, params: SettingsSetParams) -> Owner:
    # Only the fields given change. A trace port that is in force already
    # is kept as it was, so it never pins the settings file's port.
    port = params.trace_port
    if port == viewer_port(trace_setting, owner.trace_port):
        port = None
    given = {
        "zone": params.zone,
        "default_mode": params.default_mode,
        "default_thinking": params.default_thinking,
        "default_answers": params.default_answers,
        "notices_to_phone": params.notices_to_phone,
        "trace_port": port,
        "day_follows_zone": params.day_follows_zone,
        "stay_awake": params.stay_awake,
        "tell_questions": params.tell_questions,
        "tell_job_trouble": params.tell_job_trouble,
        "tell_job_news": params.tell_job_news,
        "tell_long_answers": params.tell_long_answers,
        "authentication": params.authentication,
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
        ("default_thinking", was.default_thinking, now.default_thinking),
        ("default_answers", was.default_answers, now.default_answers),
        ("notices_to_phone", was.notices_to_phone, now.notices_to_phone),
        (
            "trace_port",
            viewer_port(trace_setting, was.trace_port),
            viewer_port(trace_setting, now.trace_port),
        ),
        ("day_follows_zone", was.day_follows_zone, now.day_follows_zone),
        ("stay_awake", was.stay_awake, now.stay_awake),
        ("tell_questions", was.tell_questions, now.tell_questions),
        ("tell_job_trouble", was.tell_job_trouble, now.tell_job_trouble),
        ("tell_job_news", was.tell_job_news, now.tell_job_news),
        ("tell_long_answers", was.tell_long_answers, now.tell_long_answers),
        ("authentication", was.authentication, now.authentication),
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
    if isinstance(after, bool):
        return _switched_line(difference.field, after)
    match difference.field:
        case "zone":
            assert isinstance(after, str), after
            return harness_texts.zone_change_asked(_text_or_none(before), after)
        case "default_mode":
            assert isinstance(before, str) and isinstance(after, str)
            return harness_texts.default_mode_change_asked(before, after)
        case "default_thinking":
            return harness_texts.default_thinking_asked(str(after))
        case "default_answers":
            return harness_texts.default_answers_asked(str(after))
        case "trace_port":
            assert isinstance(after, int), after
            was = before if isinstance(before, int) else None
            return harness_texts.trace_port_change_asked(was, after)
        case "authentication":
            assert isinstance(after, str), after
            return harness_texts.AUTHENTICATION_ASKED[after]
        case _:
            raise AssertionError(f"no line for the setting {difference.field}")


def _switched_line(name: str, on: bool) -> str:
    match name:
        case "notices_to_phone":
            return harness_texts.phone_copies_asked(on)
        case "day_follows_zone":
            return harness_texts.day_turn_asked(on)
        case "stay_awake":
            return harness_texts.stay_awake_asked(on)
        case _:
            return harness_texts.telling_asked(name, on)


def _text_or_none(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _record(parts: SettingsParts, owner: Owner, viewer_up: bool) -> OwnerSettings:
    # The settings as the link gives them: the trace port in force, which
    # is the settings file's when you set none, and None when traces leave
    # this Mac.
    return OwnerSettings(
        zone=owner.zone,
        default_mode=owner.default_mode,
        default_thinking=owner.default_thinking,
        default_answers=owner.default_answers,
        notices_to_phone=owner.notices_to_phone,
        trace_port=viewer_port(parts.trace_setting, owner.trace_port),
        trace_viewer_up=viewer_up,
        day_follows_zone=owner.day_follows_zone,
        stay_awake=owner.stay_awake,
        tell_questions=owner.tell_questions,
        tell_job_trouble=owner.tell_job_trouble,
        tell_job_news=owner.tell_job_news,
        tell_long_answers=owner.tell_long_answers,
        authentication=owner.authentication,
    )


async def _answered(
    context: LinkContext, params: SettingsSetParams, answer: JsonObject
) -> JsonObject | Failure:
    """Start the viewer on a port given, then give the settings as they are now.

    Run after the act, outside its lock, since a start of the viewer and
    the question whether it is up each wait on another program. A repeat
    of the act runs it too, so a kill before the start still moves the
    viewer, and the repeat gives the settings as they are now, not as they
    were at the first answer. A port given that is in force already starts
    the viewer again all the same: that is how a repeat after a kill
    between the change and the start moves it.
    """
    parts = context.settings
    if params.trace_port is not None and parts.restart_viewer is not None:
        await parts.restart_viewer()
    owner = parts.held.get()
    record = _record(parts, owner, await parts.viewer_up())
    at_pos = answer.get("at_pos")
    if at_pos is None:
        # A repeat: the newest place now is at or after the act's own.
        head = await context.log.head()
        if isinstance(head, Failure):
            return head
        at_pos = head
    return {"settings": owner_wire.to_wire(record), "at_pos": at_pos}


READS: Mapping[str, ReadHandler] = {"settings.get": settings_get}

ACTS: Mapping[str, ActRow] = {
    "settings.set": ActRow(
        handler=settings_set, after_save=_answered, on_repeat=_answered
    )
}


async def _settings_rev(context: LinkContext) -> str | Failure:
    settings = context.settings
    return await _mark_of(settings, settings.held.get(), context.draft)


MARKS: Mapping[CollectionName, MarkOf] = {"settings": _settings_rev}
