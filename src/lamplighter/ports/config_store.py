"""The port for stored configs: each kept under the hash of its text, never changed."""

import hashlib
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.json_text import canonical_json
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.value_rules import is_hash

# The check a store runs on a record before it keeps it: None when the
# record may be kept, or the failure that says why not. The check needs
# the settings' own readers, which no port may import, so the code that
# builds a store passes it in.
type ConfigCheck = Callable[[JsonObject], Failure | None]


def config_record_id(record: JsonObject) -> str:
    """Give a record's id: the SHA-256 of its canonical JSON, as 64 hex characters.

    Raises ValueError for a record the canonical form refuses, such as one
    that holds a float. A store checks the record before it asks for its id.
    """
    return hashlib.sha256(canonical_json(record).encode("utf-8")).hexdigest()


def is_config_id(text: str) -> bool:
    """Say whether the text has the form of a config's id."""
    return is_hash(text)


class ConfigStore(Protocol):
    """Configs, each kept under its id, never changed and never removed.

    Callers can rely on this:

    - `put` runs the store's check on the record and gives that failure,
      `invalid_input`, when it refuses. Otherwise it gives the record's id.
    - `put` of a record already stored gives its id and writes nothing.
    - `get` of a stored id gives a record whose canonical JSON is, byte for
      byte, the text that was put.
    - `get` of an id never stored gives `invalid_input`, which says that no
      config of that id is stored. The failure kinds have no `not_found`;
      every store of this repo answers so for an id it does not hold.
    - A stored record never changes and is never removed: no method does
      either. A stored record whose bytes no longer hash to its id gives
      `unavailable` from `get`, naming its file, and is never read as
      another record.
    - A kill during `put` leaves the record whole or absent, and a file a
      cut write left is never read as a record.
    - Two processes may `put` at the same time, the same record or others,
      and each gets the right id.
    - `ids` gives every stored id, in no fixed order.
    - `remove_cut_writes` removes what writes cut short by a kill left,
      when it was last changed before `before`, and gives how many it
      removed. It never removes a stored record, nor a put still going on
      that began after `before`.
    - `unavailable` when the store cannot be read or written.
    """

    async def put(self, record: JsonObject) -> str | Failure:
        """Keep the record unless the check refuses it, and give its id."""
        ...

    async def get(self, config_id: str) -> JsonObject | Failure:
        """Give the record stored under this id."""
        ...

    async def ids(self) -> Sequence[str] | Failure:
        """Give the id of every stored record."""
        ...

    async def remove_cut_writes(self, before: datetime) -> int | Failure:
        """Remove what cut writes left that was last changed before `before`."""
        ...
