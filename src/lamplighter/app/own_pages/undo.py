"""The undo of a change on Lamplighter's own pages. A Compensator."""

from collections.abc import Callable

from lamplighter.app.link.chat_acts import ChatActs
from lamplighter.app.own_pages.change_tool import built, carried_out, looked_at
from lamplighter.app.own_pages.page import Asking, Change, why_not
from lamplighter.core.undo_step import NO_CONNECTORS
from lamplighter.ports import (
    Compensated,
    Compensator,
    Failure,
    JsonObject,
    PageYes,
    ToolResult,
    WayBack,
    put_back_of,
)

NOT_HERE = Failure(
    "denied",
    "none",
    "This is put back in the Lamplighter app, while Lamplighter runs.",
    "own_pages",
)
CHANGED_SINCE = "It was changed again since, so it was left as it is."


class OwnPagesUndo:
    """Puts back what a chat changed on Lamplighter's own pages. Satisfies Compensator.

    It does so only while what the change made still holds, so nothing you changed
    since is lost.
    """

    def __init__(self, acts: Callable[[], ChatActs | None]) -> None:
        """Put back through `acts`, the pages' own acts."""
        self._acts = acts

    async def compensate(self, recipe: JsonObject) -> Compensated | Failure:
        """Put the change back.

        The undo takes the yes that the way back takes before it begins, so what it
        takes is given by now. See `takes`.
        """
        back = _back_of(recipe)
        acts = self._acts()
        if acts is None:
            return NOT_HERE
        asking = _undoing(acts)
        now = await built(asking, back.step)
        if isinstance(now, Failure):
            return now
        if not isinstance(now, Change):
            return _left_as_it_is(why_not(now))
        if now.now == now.made:
            # Put back by you, or by an undo that was cut off after it.
            return Compensated(is_error=False, text="It was put back already.")
        if now.now != back.made:
            return _left_as_it_is(CHANGED_SINCE)
        done = await carried_out(asking, back.step, now.made, "strong")
        if isinstance(done, Failure):
            return done
        if done.is_error and done.effect == "none":
            return _left_as_it_is(done.text)
        return Compensated(is_error=done.is_error, text=done.text)

    async def takes(self, recipe: JsonObject) -> PageYes | Failure:
        """Give how much of a yes putting the change back takes now."""
        acts = self._acts()
        if acts is None:
            return NOT_HERE
        found = await looked_at(_undoing(acts), _back_of(recipe).step)
        if isinstance(found, Failure):
            return found
        # Where nothing is left to put back, the undo itself says why.
        return "none" if isinstance(found, ToolResult) else found[1]


class UndoWithOwnPages:
    """Undoes what a chat changed here, and all else as before. A Compensator."""

    def __init__(self, own_pages: Compensator, others: Compensator | None) -> None:
        """Put back changes on own pages with the first, and all else with the second.

        `others` is None in a process with no connectors and no Reminders.
        """
        self._own_pages = own_pages
        self._others = others

    async def compensate(self, recipe: JsonObject) -> Compensated | Failure:
        """Carry the recipe out with the one it is for."""
        if put_back_of(recipe) is not None:
            return await self._own_pages.compensate(recipe)
        if self._others is None:
            return Failure("denied", "none", NO_CONNECTORS, "own_pages")
        return await self._others.compensate(recipe)


def _left_as_it_is(why: str) -> Failure:
    return Failure("conflict", "none", why, "own_pages")


def _undoing(acts: ChatActs) -> Asking:
    # You ask for an undo, from outside every chat.
    return Asking(acts, "", knows_kept=True)


def _back_of(recipe: JsonObject) -> WayBack:
    back = put_back_of(recipe)
    if back is None:
        raise ValueError("not a recipe of a change on Lamplighter's own pages")
    return back
