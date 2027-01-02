"""Several ways to undo offered as one: Lamplighter's own, and your connectors'."""

from collections.abc import Mapping

from lamplighter.ports import (
    CHECKS_SERVER,
    REMINDERS_SERVER,
    Compensated,
    Compensator,
    Failure,
    JsonObject,
)

_CONNECTOR = "a connector, and none is approved now"
_MISSING = {
    REMINDERS_SERVER: "Lamplighter's app for Reminders, which is not here",
    CHECKS_SERVER: "Lamplighter's service, which is not running",
}


class JoinedCompensator:
    """Sends each recipe to the one that can carry it out. Satisfies Compensator.

    `own` holds one for each server name that is Lamplighter's own. A recipe of any
    other server goes to `rest`, and with no `rest` nothing is sent.
    """

    def __init__(
        self, own: Mapping[str, Compensator], rest: Compensator | None
    ) -> None:
        """Undo with the one named in `own`, and all else with `rest`."""
        self._own = own
        self._rest = rest

    async def compensate(self, recipe: JsonObject) -> Compensated | Failure:
        """Carry the recipe out with the one it is for."""
        server = str(recipe.get("server"))
        chosen = self._own.get(server, self._rest)
        if chosen is None:
            missing = _MISSING.get(server, _CONNECTOR)
            return Failure(
                "denied", "none", f"The undo needs {missing}.", "Compensator/joined"
            )
        return await chosen.compensate(recipe)
