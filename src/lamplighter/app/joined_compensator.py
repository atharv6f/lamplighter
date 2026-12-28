"""Two ways to undo offered as one: your reminders' own, and your connectors'."""

from lamplighter.ports import (
    REMINDERS_SERVER,
    Compensated,
    Compensator,
    Failure,
    JsonObject,
)


class JoinedCompensator:
    """Sends each recipe to the one that can carry it out. Satisfies Compensator.

    With no connectors, or no Reminders on this Mac, a recipe that needs them
    sends nothing.
    """

    def __init__(
        self, reminders: Compensator | None, connectors: Compensator | None
    ) -> None:
        """Undo reminders with the first, and all else with the second."""
        self._reminders = reminders
        self._connectors = connectors

    async def compensate(self, recipe: JsonObject) -> Compensated | Failure:
        """Carry the recipe out with the one it is for."""
        for_a_reminder = recipe.get("server") == REMINDERS_SERVER
        chosen = self._reminders if for_a_reminder else self._connectors
        if chosen is None:
            missing = (
                "Lamplighter's app for Reminders, which is not here"
                if for_a_reminder
                else "a connector, and none is approved now"
            )
            return Failure(
                "denied", "none", f"The undo needs {missing}.", "Compensator/joined"
            )
        return await chosen.compensate(recipe)
