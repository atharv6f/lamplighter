"""Writes one model into the settings: into a config's record, and into the file."""

import tomllib
from collections.abc import Callable, Mapping, Sequence
from typing import Any, cast

from lamplighter.adapters import TomlTable, with_entry
from lamplighter.app.config_record import Draft
from lamplighter.ports import Failure, JsonObject

_MODELS = ("models",)


def with_model(draft: Draft, fields: JsonObject) -> JsonObject:
    """Give the draft's record with the model's entry in it, new or written again."""
    settings = cast(JsonObject, draft.record["settings"])
    tables = list(cast(list[JsonObject], settings["models"]))
    at = _place_in(tables, fields["name"])
    tables[at : at + 1] = [dict(fields)]
    return {**draft.record, "settings": {**settings, "models": list(tables)}}


def entry_edit(table: JsonObject) -> Callable[[str], str | Failure]:
    """Give the edit of a settings file's text that writes the model's entry."""

    def edit(text: str) -> str | Failure:
        tables = cast(list[dict[str, Any]], tomllib.loads(text)["models"])
        at = _place_in(tables, table["name"])
        return with_entry(text, _MODELS, at, cast(TomlTable, table))

    return edit


def _place_in(tables: Sequence[Mapping[str, Any]], name: object) -> int:
    # One past the last for a model that is not there yet.
    return next(
        (at for at, table in enumerate(tables) if table["name"] == name), len(tables)
    )
