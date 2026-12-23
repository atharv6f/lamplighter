"""The settings the router reads: each model by its name, and the table of routes."""

from dataclasses import dataclass
from typing import Literal

from lamplighter.core.cost import Prices
from lamplighter.ports import ModelProfile

type RouteWhen = Literal["private", "always"]


@dataclass(frozen=True, slots=True)
class NamedModel:
    """One model entry of the settings, as the core sees it.

    `name` is the entry's own name, which routes, the log and the bench use.
    `prices` is None for a model whose replies are not priced. Such a reply
    is saved with no cost, never with a cost of 0. A model on this Mac has
    prices of 0, since its tokens cost nothing. `label` is the name a person
    knows a model on this Mac by, such as "Qwen4 35B": what a request calls
    it can be as bare as "local". A hosted model has none, since what a
    request calls it is the name its maker gave it.
    """

    name: str
    profile: ModelProfile
    prices: Prices | None
    label: str | None = None


@dataclass(frozen=True, slots=True)
class Route:
    """One row of the rule table: when it holds, and its ladder of model names.

    `models` is the ladder: the main model, and then its backups in the
    order they are tried. A run starts as low on it as it can and only
    ever moves up.
    """

    id: str
    when: RouteWhen
    models: tuple[str, ...]
