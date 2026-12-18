"""The routes a choice of which models do the work that is not private gives.

A choice sets each route that is not private to every model of its kind,
in the settings' order: the models on this Mac, the paid ones, or the
first before the second. A private route is never changed: private work
stays on this Mac whatever is chosen.
"""

from collections.abc import Callable, Sequence
from typing import cast

from lamplighter.adapters import TomlTable, with_entry
from lamplighter.app.model_settings import ModelEntry
from lamplighter.ports import Failure, JsonObject
from lamplighter.ports.owner_records import RouteChoice

PRIVATE = "private"
ROUTES = ("routes",)


def on_this_mac(entry: ModelEntry) -> bool:
    """Say whether the model runs on this Mac, so that what it is sent stays here."""
    return entry.profile.stays_on_mac


def chosen_ladder(choice: RouteChoice, entries: Sequence[ModelEntry]) -> list[str]:
    """Give the models of a route that is not private, for the choice."""
    here = [entry.name for entry in entries if on_this_mac(entry)]
    paid = [entry.name for entry in entries if not on_this_mac(entry)]
    if choice == "this_mac_only":
        return here
    if choice == "paid_only":
        return paid
    return [*here, *paid]


def chosen_routes(routes: Sequence[JsonObject], ladder: list[str]) -> list[JsonObject]:
    """Give the routes with each that is not private set to `ladder`."""
    return [
        route if route["when"] == PRIVATE else {**route, "models": list(ladder)}
        for route in routes
    ]


def routes_edit(
    routes: Sequence[JsonObject], chosen: Sequence[JsonObject]
) -> Callable[[str], str | Failure]:
    """Give the edit of a settings file's text that writes `chosen` over `routes`.

    Each route the choice changes is written whole, in its place, and
    every other byte of the file is kept.
    """

    def edit(text: str) -> str | Failure:
        for index, (old, new) in enumerate(zip(routes, chosen, strict=True)):
            if old == new:
                continue
            changed = with_entry(text, ROUTES, index, cast(TomlTable, new))
            if isinstance(changed, Failure):
                return changed
            text = changed
        return text

    return edit
