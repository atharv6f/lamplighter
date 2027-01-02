"""Made-up deleted things, for the tests that delete, bring back and empty."""

from lamplighter.ports import DeletedThing, JsonObject, SessionDelete, ThingName
from tests.sqlite.helpers import AT


def deleted_chat(
    session_id: str, at: str = AT, title: str = "Paint colors", kept_here: bool = False
) -> DeletedThing:
    """A chat as its delete saves it."""
    kept: JsonObject = {"folder": None}
    return DeletedThing(ThingName("chat", session_id), title, kept_here, at, kept=kept)


def deleted_folder(
    folder_id: str, at: str = AT, title: str = "Garden", chats: tuple[str, ...] = ()
) -> DeletedThing:
    """A folder as its delete saves it."""
    kept: JsonObject = {"chats": list(chats)}
    return DeletedThing(ThingName("folder", folder_id), title, False, at, kept=kept)


def session_delete(
    session_id: str, *unshown: str, helpers: tuple[str, ...] = ()
) -> SessionDelete:
    """The delete of a chat, which takes the unshown replies named with it."""
    return SessionDelete(deleted_chat(session_id), frozenset(unshown), helpers)
