"""Writes one model into the settings: into a config's record, and into the file."""

import tomllib
from collections.abc import Callable, Mapping, Sequence
from typing import Any, cast

from lamplighter.adapters import TomlTable, with_entry
from lamplighter.app.config_record import Draft
from lamplighter.app.model_settings import SHOWN_AS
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
    """Give the edit of a settings file's text that writes the model's entry.

    An entry written again keeps the name you gave the model.
    """

    def edit(text: str) -> str | Failure:
        tables = _tables(text)
        at = _place_in(tables, table["name"])
        before = tables[at] if at < len(tables) else {}
        kept = {SHOWN_AS: before[SHOWN_AS]} if SHOWN_AS in before else {}
        return with_entry(text, _MODELS, at, cast(TomlTable, {**table, **kept}))

    return edit


def shown_as_edit(model: str, shown_as: str | None) -> Callable[[str], str | Failure]:
    """Give the edit that writes the name you gave the model, or takes it out."""

    def edit(text: str) -> str | Failure:
        tables = _tables(text)
        at = _place_in(tables, model)
        if at == len(tables):
            return Failure(
                "invalid_input", "none", f"No model is named {model}.", "settings"
            )
        # A table inside the entry, such as its prices, stays as it is and may
        # not be named again.
        table = {
            key: value
            for key, value in tables[at].items()
            if key != SHOWN_AS and not isinstance(value, dict)
        }
        if shown_as is not None:
            table[SHOWN_AS] = shown_as
        return with_entry(text, _MODELS, at, cast(TomlTable, table))

    return edit


def _tables(text: str) -> list[dict[str, Any]]:
    return cast(list[dict[str, Any]], tomllib.loads(text)["models"])


def _place_in(tables: Sequence[Mapping[str, Any]], name: object) -> int:
    # One past the last for a model that is not there yet.
    return next(
        (at for at, table in enumerate(tables) if table["name"] == name), len(tables)
    )
