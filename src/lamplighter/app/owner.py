"""The file of your own settings, and of the phone you paired with the service.

Version 2 holds your settings apart from the phone, so the service runs
with your zone and your settings when no phone is paired. A version 1
file, which named a Telegram account and a zone and nothing else, is read
as its zone, its account under `[phone]`, and every other setting at its
default. The next write saves it as version 2.
"""

import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from lamplighter.adapters.drive import replace_flushed
from lamplighter.ports import Clock, Failure, is_time_text, is_zone
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_records import (
    ANSWER_STYLE_VALUES,
    AUTHENTICATION_VALUES,
    PERMISSION_MODE_VALUES,
    THINKING_VALUES,
    AnswerStyle,
    Authentication,
    PermissionMode,
    Thinking,
)

OWNER_FILE = "owner.toml"
# Telegram's docs say an id fits in 52 bits.
MOST_USER_ID = 2**52
_SOURCE = "Owner"
_UTC = ZoneInfo("UTC")
_KEYS = frozenset(
    {
        "v",
        "zone",
        "default_mode",
        "default_thinking",
        "default_answers",
        "notices_to_phone",
        "day_follows_zone",
        "stay_awake",
        "tell_questions",
        "tell_job_trouble",
        "tell_job_news",
        "tell_long_answers",
        "authentication",
        "trace_port",
        "keep_here",
        "keep_here_since",
        "paused_since",
        "phone",
    }
)
# The ports a TCP address can name.
LARGEST_PORT = 65_535
# A saved time, as the file holds a pairing's.
_TIME_FORM = "2026-12-17T09:30:00.000Z"
_PHONE_KEYS = frozenset({"telegram_user_id", "paired_at"})


@dataclass(frozen=True, slots=True)
class Owner:
    """Your paired Telegram account, your zone, and the settings of your own.

    `telegram_user_id` is None when no phone is paired. `zone` is None when
    you have not set one, and times are then UTC. `notices_to_phone` says
    a notice that needs you is copied to the paired phone. `default_mode`
    is the permission mode a new chat starts in, `default_thinking` how much
    its model thinks and `default_answers` how long its answers are.
    `day_follows_zone` says the spending day turns at your midnight rather
    than at UTC's.
    `tell_questions`, `tell_job_trouble`, `tell_job_news` and `tell_long_answers`
    say what the app shows a notification for.
    `trace_port` is the trace viewer's port on this Mac, or None for the
    one the settings file names. `keep_here` says all work is kept on this
    Mac, and `keep_here_since` is when you switched it on, as a saved time,
    or None while it is off or when it is not known. `paused_since` is when
    you paused all work but the chats, as a saved time, or None while it is
    not paused. `phone_paired_at` is
    when the phone was paired, in the saved time form, or None when no
    phone is or the pairing was saved before the time was.
    """

    telegram_user_id: int | None = None
    zone: str | None = None
    notices_to_phone: bool = True
    default_mode: PermissionMode = "auto"
    default_thinking: Thinking = "normal"
    default_answers: AnswerStyle = "normal"
    day_follows_zone: bool = False
    stay_awake: bool = False
    tell_questions: bool = True
    tell_job_trouble: bool = True
    tell_job_news: bool = True
    tell_long_answers: bool = True
    authentication: Authentication = "sensitive"
    trace_port: int | None = None
    keep_here: bool = False
    keep_here_since: str | None = None
    paused_since: str | None = None
    phone_paired_at: str | None = None


def zone_of(name: str) -> ZoneInfo | Failure:
    """Give the zone of that name, or say it is not one.

    The name is checked as a job's zone is. `localtime` is refused:
    it is whatever the Mac is set to at the moment, so the times of jobs
    would move when the Mac's setting does.
    """
    if not is_zone(name):
        return _invalid(f"{name!r} is not a time zone name, such as Europe/Lisbon.")
    return ZoneInfo(name)


def zone_in_use(owner: Owner) -> ZoneInfo:
    """Give the zone your times are shown in: yours, or UTC when you set none."""
    if owner.zone is None:
        return _UTC
    zone = zone_of(owner.zone)
    # read_owner has checked the name, so this is a zone.
    assert not isinstance(zone, Failure), zone
    return zone


def told_zone(owner: Owner, macs_zone: Path = Path("/etc/localtime")) -> ZoneInfo:
    """Give the zone of the times the model is told: yours, or this Mac's.

    The app shows times in this Mac's zone when you set none, so the model is
    told the same ones. `macs_zone` is the link macOS keeps to the file of
    the zone in use. With no such link, the zone is UTC.
    """
    if owner.zone is not None:
        return zone_in_use(owner)
    # The zone's name is its file's path below the `zoneinfo` folder.
    name = str(macs_zone.resolve()).rpartition("/zoneinfo/")[2]
    zone = zone_of(name)
    return _UTC if isinstance(zone, Failure) else zone


def today_for_you(folder: Path, clock: Clock) -> date:
    """Give the day it is for you now, as the file in the store's folder says."""
    owner = read_owner(folder)
    zone = told_zone(Owner() if isinstance(owner, Failure) else owner)
    return clock.now().astimezone(zone).date()


def day_zone(owner: Owner) -> ZoneInfo:
    """Give the zone whose midnight starts the spending day.

    It is yours only when you ask the day to follow it, and UTC otherwise,
    as it was before the setting.
    """
    return zone_in_use(owner) if owner.day_follows_zone else _UTC


def read_owner(folder: Path) -> Owner | Failure:
    """Give the owner saved in the store's folder, all defaults with no file."""
    path = folder / OWNER_FILE
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Owner()
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return _invalid(f"{path} cannot be read as TOML.")
    # `type` and not `==`, since `true == 1` and `2.0 == 2` in Python.
    version = data.get("v")
    if type(version) is int and version == 1:
        return _first_version(path, data)
    if type(version) is int and version == 2:
        return _second_version(path, data)
    return _invalid(f"{path} must have v = 2.")


def _first_version(path: Path, data: dict[str, JsonValue]) -> Owner | Failure:
    # The first version needed both. Other keys are let be, as its reader
    # always let them be, so a file that was read before is read now.
    user_id = _user_id(path, data.get("telegram_user_id"))
    zone = _zone(path, data.get("zone"))
    if isinstance(user_id, Failure):
        return user_id
    if isinstance(zone, Failure):
        return zone
    if user_id is None or zone is None:
        return _invalid(f"{path} must have telegram_user_id and zone.")
    return Owner(telegram_user_id=user_id, zone=zone)


def _second_version(path: Path, data: dict[str, JsonValue]) -> Owner | Failure:
    phone = _phone_of_known_keys(path, data)
    if isinstance(phone, Failure):
        return phone
    switches = _switches(path, data)
    if isinstance(switches, Failure):
        return switches
    new_chats = _new_chats(path, data)
    if isinstance(new_chats, Failure):
        return new_chats
    authentication: Authentication | Failure = _one_of(
        path, data, "authentication", AUTHENTICATION_VALUES, "sensitive"
    )
    if isinstance(authentication, Failure):
        return authentication
    trace_port = _trace_port(path, data.get("trace_port"))
    if isinstance(trace_port, Failure):
        return trace_port
    kept = _kept_here(path, data.get("keep_here", False), data.get("keep_here_since"))
    if isinstance(kept, Failure):
        return kept
    paused = _paused(path, data.get("paused_since"))
    if isinstance(paused, Failure):
        return paused
    paired = _paired_phone(path, phone)
    zone = _zone(path, data.get("zone"))
    if isinstance(paired, Failure):
        return paired
    if isinstance(zone, Failure):
        return zone
    return Owner(
        telegram_user_id=paired[0],
        zone=zone,
        notices_to_phone=switches["notices_to_phone"],
        default_mode=new_chats[0],
        default_thinking=new_chats[1],
        default_answers=new_chats[2],
        day_follows_zone=switches["day_follows_zone"],
        stay_awake=switches["stay_awake"],
        tell_questions=switches["tell_questions"],
        tell_job_trouble=switches["tell_job_trouble"],
        tell_job_news=switches["tell_job_news"],
        tell_long_answers=switches["tell_long_answers"],
        authentication=authentication,
        trace_port=trace_port,
        keep_here=kept[0],
        keep_here_since=kept[1],
        paused_since=paused,
        phone_paired_at=paired[1],
    )


def _switches(path: Path, data: dict[str, JsonValue]) -> dict[str, bool] | Failure:
    # Each setting that is on or off, as it is when the file leaves it out.
    found = {
        "notices_to_phone": True,
        "day_follows_zone": False,
        "stay_awake": False,
        "tell_questions": True,
        "tell_job_trouble": True,
        "tell_job_news": True,
        "tell_long_answers": True,
    }
    for name, unset in found.items():
        on = data.get(name, unset)
        if not isinstance(on, bool):
            return _invalid(f"{path} must have {name} true or false.")
        found[name] = on
    return found


def _phone_of_known_keys(
    path: Path, data: dict[str, JsonValue]
) -> dict[str, JsonValue] | Failure:
    # The phone's part of a file with no other key than the service knows.
    # A key the service does not know is refused rather than ignored, so a
    # misspelt setting is not silently left at its default.
    unknown = sorted(data.keys() - _KEYS)
    if unknown:
        return _invalid(f"{path} has a key the service does not know: {unknown[0]}.")
    phone = data.get("phone", {})
    if not isinstance(phone, dict) or phone.keys() - _PHONE_KEYS:
        return _invalid(
            f"{path} must have only telegram_user_id and paired_at under [phone]."
        )
    return phone


def _paired_phone(
    path: Path, phone: dict[str, JsonValue]
) -> tuple[int | None, str | None] | Failure:
    # The phone's account, and when it was paired.
    user_id = _user_id(path, phone.get("telegram_user_id"))
    if isinstance(user_id, Failure):
        return user_id
    paired_at = phone.get("paired_at")
    if paired_at is None:
        return user_id, None
    if not isinstance(paired_at, str) or not is_time_text(paired_at):
        return _invalid(f"{path} must have paired_at, a time such as {_TIME_FORM}.")
    # A time with no account is no pairing's: it is dropped.
    return user_id, None if user_id is None else paired_at


def _kept_here(
    path: Path, on: JsonValue, since: JsonValue | None
) -> tuple[bool, str | None] | Failure:
    # Whether all work is kept here, and since when. A file edited by hand
    # may switch it on with no time, which is shown as not known.
    if not isinstance(on, bool):
        return _invalid(f"{path} must have keep_here true or false.")
    if since is None:
        return on, None
    if not on:
        return _invalid(f"{path} has keep_here_since with keep_here off.")
    if not isinstance(since, str) or not is_time_text(since):
        return _invalid(f"{path} must have keep_here_since as a saved time.")
    return on, since


def _paused(path: Path, since: JsonValue | None) -> str | None | Failure:
    if since is None:
        return None
    if not isinstance(since, str) or not is_time_text(since):
        return _invalid(f"{path} must have paused_since, a time such as {_TIME_FORM}.")
    return since


def _trace_port(path: Path, found: JsonValue | None) -> int | None | Failure:
    if found is None:
        return None
    # A TOML true is a bool, which Python counts as an int: it is no port.
    if type(found) is not int or not 1 <= found <= LARGEST_PORT:
        return _invalid(f"{path} must have trace_port, from 1 to {LARGEST_PORT}.")
    return found


def _new_chats(
    path: Path, data: dict[str, JsonValue]
) -> tuple[PermissionMode, Thinking, AnswerStyle] | Failure:
    # What a new chat starts with.
    mode: PermissionMode | Failure = _one_of(
        path, data, "default_mode", PERMISSION_MODE_VALUES, "auto"
    )
    if isinstance(mode, Failure):
        return mode
    thinking: Thinking | Failure = _one_of(
        path, data, "default_thinking", THINKING_VALUES, "normal"
    )
    if isinstance(thinking, Failure):
        return thinking
    answers: AnswerStyle | Failure = _one_of(
        path, data, "default_answers", ANSWER_STYLE_VALUES, "normal"
    )
    return answers if isinstance(answers, Failure) else (mode, thinking, answers)


def _one_of[Word: str](
    path: Path,
    data: dict[str, JsonValue],
    key: str,
    words: tuple[Word, ...],
    unset: Word,
) -> Word | Failure:
    found = data.get(key, unset)
    for word in words:
        if found == word:
            return word
    return _invalid(f"{path} must have {key}, one of {', '.join(words)}.")


def _user_id(path: Path, found: JsonValue | None) -> int | None | Failure:
    if found is None:
        return None
    if type(found) is not int or not 1 <= found <= MOST_USER_ID:
        return _invalid(f"{path} must have telegram_user_id, from 1 to 2^52.")
    return found


def _zone(path: Path, found: JsonValue | None) -> str | None | Failure:
    if found is None:
        return None
    if not isinstance(found, str) or isinstance(zone_of(found), Failure):
        return _invalid(f"{path} must have zone, a time zone name.")
    return found


def owner_text(owner: Owner) -> str:
    """Give the file's text for these settings, at version 2.

    A key whose value is not set is left out. The zone was checked as a
    zone name, and the time of the pairing as a saved time, and neither
    has a quote or a backslash in it, so they need no escaping.
    """
    lines = ["v = 2"]
    if owner.zone is not None:
        lines.append(f'zone = "{owner.zone}"')
    lines.append(f'default_mode = "{owner.default_mode}"')
    lines.append(f'default_thinking = "{owner.default_thinking}"')
    lines.append(f'default_answers = "{owner.default_answers}"')
    lines.append(f"notices_to_phone = {_toml_bool(owner.notices_to_phone)}")
    lines.append(f"day_follows_zone = {_toml_bool(owner.day_follows_zone)}")
    lines.append(f"stay_awake = {_toml_bool(owner.stay_awake)}")
    lines.append(f"tell_questions = {_toml_bool(owner.tell_questions)}")
    lines.append(f"tell_job_trouble = {_toml_bool(owner.tell_job_trouble)}")
    lines.append(f"tell_job_news = {_toml_bool(owner.tell_job_news)}")
    lines.append(f"tell_long_answers = {_toml_bool(owner.tell_long_answers)}")
    lines.append(f'authentication = "{owner.authentication}"')
    if owner.trace_port is not None:
        lines.append(f"trace_port = {owner.trace_port}")
    if owner.keep_here:
        lines.append("keep_here = true")
    if owner.keep_here and owner.keep_here_since is not None:
        # A saved time has no quote or backslash in it.
        lines.append(f'keep_here_since = "{owner.keep_here_since}"')
    if owner.paused_since is not None:
        lines.append(f'paused_since = "{owner.paused_since}"')
    if owner.telegram_user_id is not None:
        lines += ["", "[phone]", f"telegram_user_id = {owner.telegram_user_id}"]
        if owner.phone_paired_at is not None:
            lines.append(f'paired_at = "{owner.phone_paired_at}"')
    return "\n".join(lines) + "\n"


def _toml_bool(value: bool) -> str:
    return "true" if value else "false"


def write_owner(folder: Path, owner: Owner) -> None | Failure:
    """Save the owner, readable by you alone, replacing any file before.

    The caller has checked the zone with `zone_of`, as `read_owner` does.

    A new copy is written and forced to the drive, then renamed over the old
    one, so a kill leaves either the old file or the new one whole. A drive
    that refuses the write is `unavailable`, and the old file, if any, stays.
    """
    try:
        replace_flushed(folder / OWNER_FILE, owner_text(owner).encode("utf-8"))
    except OSError as error:
        return Failure(
            kind="unavailable",
            effect="unknown",
            message=f"{folder / OWNER_FILE} could not be saved: {error.strerror}.",
            source=_SOURCE,
        )
    return None


def _invalid(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)
