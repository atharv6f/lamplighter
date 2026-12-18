"""The port that reads your public keys from the anchor, the one place they come from.

A key is yours because of where it was put, never because a program
said so. The anchor the service takes on your Mac is a folder only root
can write, so a key gets there only after macOS asked for an
administrator's password. Each key is one file, named by the key's id.
"""

import base64
import binascii
import hashlib
from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.owner_records import KeyAnchor

# A key the Mac's security chip makes, in the one form taken: an
# uncompressed P-256 point, the form byte and then 32 bytes each of x and y.
_POINT_BYTES = 65
_UNCOMPRESSED = 0x04


@dataclass(frozen=True, slots=True)
class AnchoredKeys:
    """What one read of an anchor found.

    `keys` holds each public key the anchor holds and takes, in base64,
    in the order of their ids. `problems` says, one line each, what it did
    not take and why: a folder others can write, a file in another form.
    `checked` is False when what the anchor holds is not known: its
    folder could not be read or trusted, or a key's file could not be
    read. Then `keys` may be missing a key the anchor holds.
    """

    keys: tuple[str, ...]
    problems: tuple[str, ...] = ()
    checked: bool = True


class Anchor(Protocol):
    """A place your public keys are read from, and which one it is.

    Callers can rely on this:
    - `kind` names the anchor, as `key.list` lists it.
    - `read` gives every key the anchor holds now and takes. A key file
      holds the base64 of the key, and is named by the key's id
      (`key_id_of`). A file in any other form is left out, with a line in
      `problems`, so a stray file never stands for a key.
    - An anchor that holds no key yet, with no folder at all, gives no
      keys and no problems.
    - An anchor it cannot trust, or cannot read, gives no keys, says why
      in `problems`, and is not `checked`. A key's file that cannot be
      read leaves the read not `checked` too, as a moment's failure must
      never look like a key taken out. `read` never raises and never
      fails: no key is ever taken from a place it could not check.
    - It only reads. Nothing in the service writes an anchor.
    """

    kind: KeyAnchor

    async def read(self) -> AnchoredKeys:
        """Give the keys the anchor holds now and takes, and what it did not take."""
        ...


def key_id_of(public_key: str) -> str | None:
    """Give a public key's id: the lower-case hex SHA-256 of its bytes.

    None when the key is not the base64 of an uncompressed P-256 point,
    the one form the Mac's security chip gives. So a key has one
    spelling, and one id.
    """
    try:
        point = base64.b64decode(public_key, validate=True)
    except (binascii.Error, ValueError):
        return None
    if len(point) != _POINT_BYTES or point[0] != _UNCOMPRESSED:
        return None
    # Base64 can spell the same bytes two ways at its end. Only the
    # standard spelling is taken.
    if base64.b64encode(point).decode("ascii") != public_key:
        return None
    return hashlib.sha256(point).hexdigest()
