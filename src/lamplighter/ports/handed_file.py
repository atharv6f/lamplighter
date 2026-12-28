"""A file in the arguments of a call that the app hands over."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from lamplighter.ports.blob_store import BlobHandle
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.value_rules import is_hash

_KEYS = frozenset({"name", "size", "sha256", "media_type"})

# The argument as a tool lists it. It is one object, so that you are shown one
# file on the card and no part of it can be changed there.
HANDED_FILE_SCHEMA: JsonObject = {
    "type": "object",
    "properties": {
        "name": {"type": "string", "minLength": 1},
        "size": {"type": "integer", "minimum": 0},
        "sha256": {"type": "string", "minLength": 64, "maxLength": 64},
        "media_type": {"type": "string", "minLength": 1},
    },
    "required": ["name", "size", "sha256", "media_type"],
    "additionalProperties": False,
}


@dataclass(frozen=True, slots=True)
class HandedFile:
    """A file made before you were asked: its name, and where its bytes are kept.

    Your yes is to these very bytes. What it was made from may change while
    you read the card, and the file stays as it was.
    """

    name: str
    file: BlobHandle

    @property
    def argument(self) -> JsonObject:
        """The file as an argument of a call."""
        return {
            "name": self.name,
            "size": self.file.size,
            "sha256": self.file.sha256,
            "media_type": self.file.media_type,
        }


def handed_file(argument: Mapping[str, Any]) -> HandedFile | None:
    """Read the file from an argument, or None when it isn't one."""
    name, digest = argument.get("name"), argument.get("sha256")
    size, kind = argument.get("size"), argument.get("media_type")
    if (
        frozenset(argument) != _KEYS
        or not isinstance(digest, str)
        or not is_hash(digest)
    ):
        return None
    if not isinstance(name, str) or not isinstance(kind, str) or type(size) is not int:
        return None
    return HandedFile(name, BlobHandle(digest, size, kind))
