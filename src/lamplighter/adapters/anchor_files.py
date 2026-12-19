"""The form of one key's file in an anchor's folder, which both anchors read.

A key's file is named by the key's id and holds the key's base64, with
or without a newline after it. The name must be the id of what the file
holds, so a key cannot stand under another key's name.
"""

import re

from lamplighter.ports import key_id_of

# A key's id: the hex SHA-256 of its bytes, in lower case.
_KEY_ID = re.compile(r"[0-9a-f]{64}")
# A key's base64 is 88 characters. A file is read no further than this,
# so a huge file costs nothing, and what is read of it is no key.
MAX_KEY_FILE_BYTES = 1024


def is_key_name(name: str) -> bool:
    """Say whether a file's name is a key's id."""
    return _KEY_ID.fullmatch(name) is not None


def key_in_file(name: str, data: bytes) -> str | None:
    """Give the key a file named `name` holds, or None when it holds no such key."""
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        return None
    key = text.removesuffix("\n")
    return key if key_id_of(key) == name else None
