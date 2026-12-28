"""Names of places that a test gave. A PlaceNames for tests."""

from collections.abc import Mapping

from lamplighter.ports import JsonObject, PlaceNamed


class FakePlaceNames:
    """Names the places of the tools it was given. Satisfies PlaceNames.

    `arguments` says which argument of each tool holds the place, and `names`
    what each place is called. A place that is not there can't be read.
    """

    def __init__(self, arguments: Mapping[str, str], names: Mapping[str, str]) -> None:
        """Know the names of these places, for calls of these tools."""
        self._arguments = arguments
        self._names = names

    async def name_of(self, tool: str, arguments: JsonObject) -> PlaceNamed | None:
        """Give the place a call names, with the name a test gave it."""
        argument = self._arguments.get(tool)
        place = None if argument is None else arguments.get(argument)
        if not isinstance(place, str) or not place:
            return None
        return PlaceNamed(place, self._names.get(place))
