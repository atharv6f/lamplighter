"""Gives the note the model reads after an undo, from its saved end."""

from lamplighter.core.harness_texts import undo_note
from lamplighter.core.undo_plan import UndoScope
from lamplighter.core.undo_text import scope_words
from lamplighter.ports import JsonObject, from_stored


def undone_note(payload: JsonObject) -> str:
    """Give the note for an `effects_undone` payload.

    The rebuilt transcript and the request the model is sent both read it
    from here, so the two never tell the model different things.
    """
    scope, undone = payload.get("scope"), payload.get("undone")
    left = payload.get("left")
    if not isinstance(undone, list) or type(left) is not int:
        raise ValueError("effects_undone counts what it put back and what it left")
    words = scope_words(from_stored(UndoScope, scope))
    return undo_note(words, len(undone), left)
