"""The providers you can find by name and add an account at, with their models.

They come from a list kept in this repo, which `scripts/other_providers.py`
writes, so a search asks nobody. The list is also what says where a key for
one of them goes, so no list fetched later can send a key elsewhere.
"""

import functools
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib import resources
from typing import cast

from lamplighter.app.model_catalog import CatalogModel
from lamplighter.core import Prices

_FILE = "other_providers.json"

type _Row = Mapping[str, object]


@dataclass(frozen=True, slots=True)
class OtherProvider:
    """One provider of the list.

    `name` is its name in the settings and in the Keychain, `address` where
    its models are called, and `page` its own page about them.
    """

    name: str
    label: str
    address: str
    page: str
    _rows: tuple[tuple[object, ...], ...] = field(repr=False)

    def models(self) -> tuple[CatalogModel, ...]:
        """Give its models, newest first.

        They are read as they are asked for: the list has thousands.
        """
        return tuple(_model(row) for row in self._rows)


@functools.cache
def other_providers() -> Mapping[str, OtherProvider]:
    """Read the list once, by name. It is part of the code, so a wrong one is a bug."""
    text = resources.files("lamplighter.app").joinpath(_FILE).read_text("utf-8")
    rows = cast(list[_Row], json.loads(text))
    return {str(row["name"]): _provider(row) for row in rows}


def _provider(row: _Row) -> OtherProvider:
    models = cast(list[list[object]], row["models"])
    return OtherProvider(
        name=str(row["name"]),
        label=str(row["label"]),
        address=str(row["address"]),
        page=str(row["page"]),
        _rows=tuple(tuple(model) for model in models),
    )


def _model(row: tuple[object, ...]) -> CatalogModel:
    # The script's order: the id, the name to show, the window, the most
    # output, whether it takes images, and the prices where they are known.
    model_id, label, window, most, images, *prices = row
    return CatalogModel(
        id=cast(str, model_id),
        label=cast(str, label),
        window=cast(int, window),
        max_output=cast(int, most),
        images=cast(bool, images),
        prices=Prices(*cast(list[int], prices)) if prices else None,
    )
