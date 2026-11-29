"""The file that names you to the service: your Telegram account and your zone."""

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from lamplighter.ports import Failure

OWNER_FILE = "owner.toml"
# Telegram's docs say an id fits in 52 bits.
MOST_USER_ID = 2**52
_SOURCE = "Owner"


@dataclass(frozen=True, slots=True)
class Owner:
    """Your Telegram account's numeric id, and the zone your times are shown in."""

    telegram_user_id: int
    zone: str


def zone_of(name: str) -> ZoneInfo | Failure:
    """Give the zone of that name, or say it is not one.

    `localtime` is refused: it is whatever the Mac is set to at the moment,
    so the times of jobs would move when the Mac's setting does.
    """
    if name != "localtime":
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return _invalid(f"{name!r} is not a time zone name, such as Europe/Lisbon.")


def read_owner(folder: Path) -> Owner | None | Failure:
    """Give the owner saved in the store's folder, or None when there is no file."""
    path = folder / OWNER_FILE
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return _invalid(f"{path} cannot be read as TOML.")
    user_id = data.get("telegram_user_id")
    zone = data.get("zone")
    if data.get("v") != 1:
        return _invalid(f"{path} must have v = 1.")
    if type(user_id) is not int or not 1 <= user_id <= MOST_USER_ID:
        return _invalid(f"{path} must have telegram_user_id, from 1 to 2^52.")
    if not isinstance(zone, str) or isinstance(zone_of(zone), Failure):
        return _invalid(f"{path} must have zone, a time zone name.")
    return Owner(telegram_user_id=user_id, zone=zone)


def write_owner(folder: Path, owner: Owner) -> None:
    """Save the owner, readable by you alone, replacing any file before.

    A new copy is written and forced to the drive, then renamed over the old
    one, so a kill leaves either the old file or the new one whole.
    """
    text = (
        f'v = 1\ntelegram_user_id = {owner.telegram_user_id}\nzone = "{owner.zone}"\n'
    )
    path = folder / OWNER_FILE
    fresh = folder / f"{OWNER_FILE}.new"
    held = os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        # A copy left by a kill keeps its own mode when it is opened again.
        os.fchmod(held, 0o600)
        os.write(held, text.encode("utf-8"))
        os.fsync(held)
    finally:
        os.close(held)
    os.replace(fresh, path)
    folder_handle = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(folder_handle)
    finally:
        os.close(folder_handle)


def _invalid(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)
