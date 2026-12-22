"""The routes that your choice of models gives, and the edit that writes them.

A choice of a kind sets each route that is not private to every model of
that kind, in the settings' order: the models on this Mac, the paid ones,
or the first before the second. It never changes a private route.

A model set for one use changes the route that always holds: the main
model is its first, and the backup its second. A private route then holds
those of the two that are on this Mac, and stays as it is with neither.
The model of private chats is a private route's only one, until a main or a
backup model on this Mac is set.
"""

from collections.abc import Callable, Collection, Sequence
from typing import cast

from lamplighter.adapters import TomlTable, with_entry
from lamplighter.app.model_settings import ModelEntry
from lamplighter.ports import Failure, JsonObject
from lamplighter.ports.owner_records import ModelUse, RouteChoice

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


def models_in_use(routes: Sequence[JsonObject]) -> dict[ModelUse, str]:
    """Give the model of each use that has one, by the use."""
    found: dict[ModelUse, str] = {}
    for route in routes:
        if route["when"] == PRIVATE:
            continue
        ladder = cast(list[str], route["models"])
        found["main"] = ladder[0]
        if len(ladder) > 1:
            found["backup"] = ladder[1]
    return found


def private_model(routes: Sequence[JsonObject], here: Collection[str]) -> str | None:
    """Give the model a private chat starts on, or None when none is on this Mac.

    With no private route, a private chat takes the route that always
    holds, as any other does, and only its models on this Mac.
    """
    private = [route for route in routes if route["when"] == PRIVATE]
    names = [
        name for route in private or routes for name in cast(list[str], route["models"])
    ]
    return next((name for name in names if name in here), None)


def private_routes(routes: Sequence[JsonObject], model: str) -> list[JsonObject]:
    """Give the routes with `model` as the one that answers private chats."""
    return [
        {**route, "models": [model]} if route["when"] == PRIVATE else route
        for route in routes
    ]


def assigned_routes(
    routes: Sequence[JsonObject],
    use: ModelUse | None,
    model: str | None,
    here: Collection[str],
) -> list[JsonObject]:
    """Give the routes with `model` set for `use`. None leaves no backup.

    With no use the routes stay as they are.

    `here` names the models on this Mac. A model for private chats changes
    a private route alone.
    The route is written as the models the page shows for it, so a ladder
    you wrote longer by hand is cut to them. A main model that was the
    backup leaves no backup.
    """
    if use is None:
        return list(routes)
    if use == "private" and model is not None:
        return private_routes(routes, model)
    now = models_in_use(routes)
    main = model if use == "main" else now["main"]
    backup = model if use == "backup" else now.get("backup")
    named = [name for name in (main, backup) if name is not None]
    ladder = list(dict.fromkeys(named))
    private = [name for name in ladder if name in here]
    return [
        {**route, "models": list(private)}
        if route["when"] == PRIVATE and private
        else route
        for route in chosen_routes(routes, ladder)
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
