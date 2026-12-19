"""An undo over the connectors of the time it runs, whichever build gave its tools."""

from collections.abc import Callable

from lamplighter.ports import Compensated, Compensator, Failure, JsonObject


class CurrentCompensator:
    """Undoes over the connectors of now. Satisfies Compensator.

    Your connectors are built again when you approve, switch or sign out
    of one, so a run that began before then undoes over the links of now,
    under what is approved now. With no connector approved now, nothing
    is sent.
    """

    def __init__(self, now: Callable[[], Compensator | None]) -> None:
        """Undo through the compensator `now` gives at each call."""
        self._now = now

    async def compensate(self, recipe: JsonObject) -> Compensated | Failure:
        """Make the recipe's call over the connectors of now, or send nothing."""
        compensator = self._now()
        if compensator is None:
            return Failure(
                kind="denied",
                effect="none",
                message="The undo needs a connector, and none is approved now.",
                source="Compensator/current",
            )
        return await compensator.compensate(recipe)
