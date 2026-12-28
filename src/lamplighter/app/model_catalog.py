"""The models each provider offers, with their limits and prices.

They come from a list kept in this repo, which `scripts/model_catalog.py`
writes, so showing them asks nobody. A model newer than the list is not on
it. You can still write one into the settings by hand.
"""

import functools
import json
from dataclasses import dataclass
from importlib import resources
from typing import cast

from lamplighter.app.model_settings import (
    API,
    CHAT_COMPLETIONS,
    PROVIDERS,
    most_cache_hints,
    sees_unless_said,
    thinking_fields,
)
from lamplighter.app.thinking_levels import hosted_levels
from lamplighter.core import Prices
from lamplighter.ports import JsonObject, JsonValue, from_plain, to_plain

_FILE = "model_catalog.json"
# How many calls run at once for one model, as the settings this product
# ships with have it. It is far below the limit of any account.
_AT_ONCE = 4
# How far a provider's count of a prompt may be off, in thousandths. They
# call it an estimate. The live test found no gap at all.
_COUNT_ERROR = 50


@dataclass(frozen=True, slots=True)
class CatalogModel:
    """One model of a provider. `id` is what the provider calls it.

    `images` says that it sees images. `prices` is None where the list has
    none.
    """

    id: str
    label: str
    window: int
    max_output: int
    images: bool
    prices: Prices | None


@dataclass(frozen=True, slots=True)
class CatalogProvider:
    """One provider, with its newest models first.

    `name` is its name in the settings and in the Keychain, `key_page`
    the page where you make a key, and `credit_page` the one where you add
    credit. Each is None where nobody has said.
    """

    name: str
    label: str
    key_page: str | None
    credit_page: str | None
    models: tuple[CatalogModel, ...]

    def model(self, model_id: str) -> CatalogModel | None:
        """Give the model the provider calls `model_id`, or None."""
        return next((model for model in self.models if model.id == model_id), None)


@functools.cache
def model_catalog() -> tuple[CatalogProvider, ...]:
    """Read the list once. It is part of the code, so one that is wrong is a bug."""
    text = resources.files("lamplighter.app").joinpath(_FILE).read_text("utf-8")
    rows = cast(list[JsonValue], json.loads(text))
    return tuple(from_plain(CatalogProvider, row) for row in rows)


def hosted_entry(provider: str, model: CatalogModel, name: str) -> dict[str, JsonValue]:
    """Give the settings of a provider's model, under `name`, without its label."""
    entry: dict[str, JsonValue] = {
        "name": name,
        "adapter": provider,
        "model": model.id,
        "window": model.window,
        "max_output": model.max_output,
        "tool_calls": True,
        "cache_hints": most_cache_hints(provider),
        "count_error_permille": _COUNT_ERROR,
        "concurrent_requests": _AT_ONCE,
    }
    if provider not in PROVIDERS:
        entry[API] = CHAT_COMPLETIONS
    if model.images != sees_unless_said(provider):
        entry["images"] = model.images
    entry.update(thinking_fields(hosted_levels(provider, model.id)))
    if model.prices is not None:
        # The settings leave a price out where there is none.
        prices = cast(JsonObject, to_plain(model.prices))
        entry["prices"] = {
            kind: price for kind, price in prices.items() if price is not None
        }
    return entry


def models_as_listed(record: JsonObject) -> list[JsonValue]:
    """Give the names of a config record's models that are just as the list has them."""
    settings = cast(JsonObject, record["settings"])
    tables = cast(list[JsonObject], settings["models"])
    return [table["name"] for table in tables if table in _listed_as(table)]


def _listed_as(table: JsonObject) -> list[JsonObject]:
    return [
        hosted_entry(provider.name, model, cast(str, table["name"]))
        for provider in model_catalog()
        for model in provider.models
        if (provider.name, model.id) == (table["adapter"], table["model"])
    ]
