"""Reads a change that a model wrote loosely as the one thing it can mean. Pure.

Each case here was seen with a model on this Mac, which wrote the same change
again in another form after each refusal. Only a change with one possible meaning
is read. One with two is refused, in words that say what to send.
"""

from lamplighter.ports import LAST, ArtifactForm, JsonObject, JsonValue

_TWO_TEXTS = (
    "{do} takes its words in text alone, and here new says something else. Give all"
    " of them in text, and leave new out."
)
_OLD_IN_WRITE = (
    "write puts a whole new text in place of all that is there, and old is only for"
    " replace. To put words in place of others, use replace with old and new. To"
    " write it all anew, use write with text and without old."
)


def meant(form: ArtifactForm, change: JsonObject) -> JsonObject | str:
    """Give the change in the form it was asked for, or say why it isn't clear."""
    do = change.get("do")
    if do not in ("replace", "write", "add"):
        return change
    plain = _with_place(form, dict(change))
    return plain if do == "replace" else _with_text(plain)


def _with_text(change: dict[str, JsonValue]) -> JsonObject | str:
    """Take the words of a write or an add from `new`, where only that has them."""
    if change["do"] == "write" and "old" in change:
        return _OLD_IN_WRITE
    new = change.pop("new", None)
    if new is None or new == change.get("text"):
        return change
    if "text" in change:
        return _TWO_TEXTS.format(do=change["do"])
    return {**change, "text": new}


def _with_place(
    form: ArtifactForm, change: dict[str, JsonValue]
) -> dict[str, JsonValue]:
    """Read the type, such as `whiteboard`, in place of an id as all of it.

    A whiteboard has no order, so what is added to one needs no place.
    """
    whole = change.get("part") == form.type
    if whole:
        del change["part"]
    if change["do"] != "add":
        return change
    if change.get("after") == form.type:
        change["after"] = LAST
    named = any(name in change for name in ("part", "after", "before"))
    if not named and (whole or form.type == "whiteboard"):
        change["after"] = LAST
    return change
