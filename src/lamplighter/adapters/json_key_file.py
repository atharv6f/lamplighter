"""The keys you enrolled, in `signing_keys.json` in the store's folder. A KeyFile."""

import asyncio
import json
from pathlib import Path
from typing import cast

from lamplighter.adapters.drive import replace_flushed
from lamplighter.ports import EnrolledKey, Failure, canonical_json, key_id_of
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_records import KEY_ANCHOR_VALUES

KEY_FILE = "signing_keys.json"
_SOURCE = "KeyFile/json"
_VERSION = 1


class _NotKeys(Exception):
    """The file is there and is not one this code wrote."""


class JsonKeyFile:
    """Keeps the enrolled keys in one file, replaced whole. Satisfies KeyFile.

    Each write puts a new copy beside the file, forces it to the drive and
    renames it over the old one, so a kill leaves one or the other. A file
    in any other shape is never guessed at.
    """

    def __init__(self, store: Path) -> None:
        """Keep the keys of the store in `store`."""
        self._path = store / KEY_FILE

    async def read(self) -> tuple[EnrolledKey, ...] | Failure:
        """Give every enrolled key, or none before the first write."""
        try:
            return await asyncio.to_thread(self._read)
        except _NotKeys as error:
            return _unusable(f"The key file is not one this service wrote: {error}")
        except OSError as error:
            return _unusable(f"The key file cannot be read: {error.strerror}.")

    async def write(self, keys: tuple[EnrolledKey, ...]) -> Failure | None:
        """Replace every enrolled key with `keys`."""
        plain: JsonObject = {
            "v": _VERSION,
            "keys": [_plain(key) for key in keys],
        }
        data = canonical_json(plain).encode("utf-8")
        try:
            await asyncio.to_thread(replace_flushed, self._path, data)
        except OSError as error:
            return _unusable(f"The key file cannot be written: {error.strerror}.")
        return None

    def _read(self) -> tuple[EnrolledKey, ...]:
        try:
            data = self._path.read_bytes()
        except FileNotFoundError:
            return ()
        try:
            plain = cast(JsonValue, json.loads(data))
        except ValueError as error:
            raise _NotKeys("it is not JSON") from error
        if not isinstance(plain, dict) or plain.get("v") != _VERSION:
            raise _NotKeys("it has no version this service reads")
        keys = plain.get("keys")
        if not isinstance(keys, list):
            raise _NotKeys("it has no list of keys")
        return tuple(_key(each) for each in keys)


def _plain(key: EnrolledKey) -> JsonObject:
    return {
        "id": key.id,
        "public_key": key.public_key,
        "anchor": key.anchor,
        "enrolled_at": key.enrolled_at,
        "last_used_at": key.last_used_at,
        "uses": key.uses,
    }


def _key(plain: JsonValue) -> EnrolledKey:
    if not isinstance(plain, dict):
        raise _NotKeys("a key is not an object")
    texts = {name: plain.get(name) for name in ("id", "public_key", "enrolled_at")}
    anchor, last, uses = (
        plain.get("anchor"),
        plain.get("last_used_at"),
        plain.get("uses"),
    )
    if not all(isinstance(text, str) for text in texts.values()):
        raise _NotKeys("a key has a field that is not text")
    if anchor not in KEY_ANCHOR_VALUES or not (last is None or isinstance(last, str)):
        raise _NotKeys("a key names no anchor, or its last use is not a time")
    if not isinstance(uses, int) or isinstance(uses, bool) or uses < 0:
        raise _NotKeys("a key's uses are not a count")
    if key_id_of(str(texts["public_key"])) != texts["id"]:
        raise _NotKeys("a key is not under its own id")
    return EnrolledKey(
        id=str(texts["id"]),
        public_key=str(texts["public_key"]),
        anchor=anchor,
        enrolled_at=str(texts["enrolled_at"]),
        last_used_at=last,
        uses=uses,
    )


def _unusable(message: str) -> Failure:
    return Failure(kind="unavailable", effect="none", message=message, source=_SOURCE)
