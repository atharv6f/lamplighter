"""The file of your own settings, and of the phone you paired with the service.

Version 2 holds your settings apart from the phone, so the service runs
with your zone and your settings when no phone is paired. A version 1
file, which named a Telegram account and a zone and nothing else, is read
as its zone, its account under `[phone]`, and every other setting at its
default. The next write saves it as version 2.
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from lamplighter.adapters.drive import replace_flushed
from lamplighter.ports import Failure, is_zone
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_records import PERMISSION_MODE_VALUES, PermissionMode

OWNER_FILE = "owner.toml"
# Telegram's docs say an id fits in 52 bits.
MOST_USER_ID = 2**52
_SOURCE = "Owner"
_KEYS = frozenset({"v", "zone", "default_mode", "notices_to_phone", "phone"})
_PHONE_KEYS = frozenset({"telegram_user_id"})


@dataclass(frozen=True, slots=True)
class Owner:
    """Your paired Telegram account, your zone, and the settings of your own.

    `telegram_user_id` is None when no phone is paired. `zone` is None when
    you have not set one, and times are then UTC. `notices_to_phone` says
    a notice that needs you is copied to the paired phone. `default_mode`
    is the permission mode a new chat starts in.
    """

    telegram_user_id: int | None = None
    zone: str | None = None
    notices_to_phone: bool = True
    default_mode: PermissionMode = "auto"


def zone_of(name: str) -> ZoneInfo | Failure:
    """Give the zone of that name, or say it is not one.

    The name is checked as the jobs file's zone is. `localtime` is refused:
    it is whatever the Mac is set to at the moment, so the times of jobs
    would move when the Mac's setting does.
    """
    if not is_zone(name):
        return _invalid(f"{name!r} is not a time zone name, such as Europe/Lisbon.")
    return ZoneInfo(name)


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
    # A key the service does not know is refused rather than ignored, so a
    # misspelt setting is not silently left at its default.
    unknown = sorted(data.keys() - _KEYS)
    if unknown:
        return _invalid(f"{path} has a key the service does not know: {unknown[0]}.")
    phone = data.get("phone", {})
    if not isinstance(phone, dict) or phone.keys() - _PHONE_KEYS:
        return _invalid(f"{path} must have only telegram_user_id under [phone].")
    notices_to_phone = data.get("notices_to_phone", True)
    if not isinstance(notices_to_phone, bool):
        return _invalid(f"{path} must have notices_to_phone true or false.")
    default_mode = _default_mode(path, data.get("default_mode", "auto"))
    if isinstance(default_mode, Failure):
        return default_mode
    user_id = _user_id(path, phone.get("telegram_user_id"))
    zone = _zone(path, data.get("zone"))
    if isinstance(user_id, Failure):
        return user_id
    if isinstance(zone, Failure):
        return zone
    return Owner(
        telegram_user_id=user_id,
        zone=zone,
        notices_to_phone=notices_to_phone,
        default_mode=default_mode,
    )


def _default_mode(path: Path, found: JsonValue) -> PermissionMode | Failure:
    for mode in PERMISSION_MODE_VALUES:
        if found == mode:
            return mode
    named = ", ".join(PERMISSION_MODE_VALUES)
    return _invalid(f"{path} must have default_mode, one of {named}.")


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
    zone name, which has no quote or backslash in it, so it needs no
    escaping.
    """
    lines = ["v = 2"]
    if owner.zone is not None:
        lines.append(f'zone = "{owner.zone}"')
    lines.append(f'default_mode = "{owner.default_mode}"')
    lines.append(f"notices_to_phone = {'true' if owner.notices_to_phone else 'false'}")
    if owner.telegram_user_id is not None:
        lines += ["", "[phone]", f"telegram_user_id = {owner.telegram_user_id}"]
    return "\n".join(lines) + "\n"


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
