"""Stored configs kept in memory, for tests."""

from collections.abc import Sequence
from datetime import datetime
from typing import cast

from lamplighter.ports import (
    ConfigCheck,
    ConfigStore,
    Failure,
    JsonObject,
    canonical_json,
    config_record_id,
    read_saved_json,
)

_SOURCE = "config_store"


class InMemoryConfigStore(ConfigStore):
    """Keeps each config's canonical text by its id, if the check allows it."""

    def __init__(self, refused: ConfigCheck) -> None:
        """Start with no configs. `refused` checks each record put."""
        self._refused = refused
        self._texts: dict[str, str] = {}

    async def put(self, record: JsonObject) -> str | Failure:
        """Keep the record unless the check refuses it, and give its id."""
        refused = self._refused(record)
        if refused is not None:
            return refused
        config_id = config_record_id(record)
        self._texts.setdefault(config_id, canonical_json(record))
        return config_id

    async def get(self, config_id: str) -> JsonObject | Failure:
        """Give the record stored under this id, read back from its text."""
        text = self._texts.get(config_id)
        if text is None:
            return Failure(
                kind="invalid_input",
                effect="none",
                message=f"No config of the id {config_id[:64]!r} is stored.",
                source=_SOURCE,
            )
        # Only records, which are objects, were put.
        return cast(JsonObject, read_saved_json(text))

    async def ids(self) -> Sequence[str] | Failure:
        """Give the id of every stored config."""
        return tuple(self._texts)

    async def remove_cut_writes(self, before: datetime) -> int | Failure:
        """Remove nothing: a put in memory is never cut short."""
        return 0
