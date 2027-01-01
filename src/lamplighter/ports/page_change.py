"""The undo recipe of a change on one of Lamplighter's own pages, and what it says.

It has the form of a connector's undo, one call of a tool of a server, so the
undo carries it out as it does any other. No connector can take the server's
name: a connector's has no underscore.
"""

from dataclasses import dataclass

from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.plain import from_stored, to_plain

OWN_PAGES_SERVER = "lamplighter_pages"
_PUT_BACK = "put_back"
# The mark of a change that only you can take back, on the page it is on.
_NO_WAY_BACK = "no_way_back"


@dataclass(frozen=True, slots=True)
class PageStep:
    """One change as the tool for it takes it: what to do, with what, and to what."""

    do: str
    what: str
    to: str | None = None


@dataclass(frozen=True, slots=True)
class PageChange:
    """A change on one of Lamplighter's own pages, as you are shown it.

    `line` is what is so after it, and `was` what it was before. `page` and `id`
    are what its line opens.
    """

    line: str
    page: str
    was: str | None = None
    id: str | None = None


@dataclass(frozen=True, slots=True)
class WayBack:
    """How a change is put back: the step that does it, and what the change made.

    The step is taken only while `made` still holds, so an undo never takes away
    what you changed since. None is a change that leaves nothing to compare.
    """

    change: PageChange
    step: PageStep
    made: str | None


def put_back_recipe(back: WayBack) -> JsonObject:
    """Give the recipe that puts the change back."""
    return {
        "kind": "compensate",
        "v": 1,
        "server": OWN_PAGES_SERVER,
        "tool": _PUT_BACK,
        "arguments": to_plain(back),
    }


def put_back_of(recipe: JsonObject) -> WayBack | None:
    """Give how a recipe puts a change back, or None for any other recipe."""
    if recipe.get("server") != OWN_PAGES_SERVER:
        return None
    given = recipe.get("arguments")
    if recipe.get("kind") != "compensate" or not isinstance(given, dict):
        raise ValueError("not a recipe of a change on Lamplighter's own pages")
    return from_stored(WayBack, given)


def no_way_back_recipe(change: PageChange) -> JsonObject:
    """Give what stands in a recipe's place for a change with no undo.

    It carries nothing out. It keeps what the change was, for its line.
    """
    return {"kind": _NO_WAY_BACK, "v": 1, "change": to_plain(change)}


def page_change_of(recipe: JsonObject | None) -> PageChange | None:
    """Give the change a recipe is of, with a way back or none, or None for another."""
    if recipe is None:
        return None
    if recipe.get("kind") == _NO_WAY_BACK:
        return from_stored(PageChange, recipe["change"])
    back = put_back_of(recipe)
    return None if back is None else back.change
