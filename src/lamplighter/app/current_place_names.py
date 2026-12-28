"""The names of places over the connectors of the time a question is asked."""

from collections.abc import Callable

from lamplighter.ports import JsonObject, PlaceNamed, PlaceNames


class CurrentPlaceNames:
    """Asks the connectors of now. Satisfies PlaceNames.

    Your connectors are built again when you approve, switch or sign out of
    one. With none approved now, no call has a place to name.
    """

    def __init__(self, now: Callable[[], PlaceNames | None]) -> None:
        """Ask the names `now` gives at each call."""
        self._now = now

    async def name_of(self, tool: str, arguments: JsonObject) -> PlaceNamed | None:
        """Name the place over the connectors of now."""
        names = self._now()
        return None if names is None else await names.name_of(tool, arguments)
