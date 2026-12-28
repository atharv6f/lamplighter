"""What a question saves of the place its change would send to."""

from lamplighter.core.run_deps import Deps
from lamplighter.ports import JsonObject, JsonValue


async def goes_to(tool: str, arguments: JsonObject, deps: Deps) -> JsonObject:
    """Give the field that names the place, or nothing for a change that has none.

    It is read once, as the question is put, so the card shows the same name
    for as long as it stands. The id beside it says which place it names, since
    you can write another on the card.
    """
    if deps.place_names is None:
        return {}
    place = await deps.place_names.name_of(tool, arguments)
    if place is None:
        return {}
    saved: dict[str, JsonValue] = {"id": place.id, "name": place.name}
    return {"goes_to": saved}
