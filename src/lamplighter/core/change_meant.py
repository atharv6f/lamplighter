"""Reads a change that a model wrote loosely as the one thing it can mean. Pure.

Each case here was seen with a model on this Mac, which wrote the same change
again in another form after each refusal. Only a change with one possible meaning
is read. One with two is refused, in words that say what to send.
"""

import re

from lamplighter.ports import LAST, ArtifactAt, ArtifactForm, JsonObject, JsonValue

# How a text with parts under it opens: a heading's marks, a tag, or JSON.
_OPENING = re.compile(r"\s*(?:```json\s*)?(#+(?= )|<\w+|\{)")
_BOX = re.compile(r'"id"\s*:\s*"([^"]+)"')
_TWO_TEXTS = (
    "{do} takes its words in text alone, and here new says something else. Give all"
    " of them in text, and leave new out."
)
_OLD_IN_WRITE = (
    "write puts a whole new text in place of all that is there, and old is only for"
    " replace. To put words in place of others, use replace with old and new. To"
    " write it all anew, use write with text and without old."
)
_ONLY_SOME = (
    "write puts a whole new text in place of all that is there, and new alone does"
    " not say that all of it goes. To write it all anew, give all of it in text. To"
    " put words in place of others, use replace with old and new. To put more beside"
    " what is there, use add."
)
# It names no table: a name can be a stranger's words, and a refusal is read as the
# harness's own.
_WHICH_TABLE = (
    "The sheet has several tables. To put something in one, give that table's id as"
    " part. To add a table, use after last."
)


def meant(form: ArtifactForm, at: ArtifactAt, change: JsonObject) -> JsonObject | str:
    """Give the change in the form it was asked for, or say why it isn't clear."""
    do = change.get("do")
    if do not in ("replace", "write", "add"):
        return change
    to_all = form.type in (change.get("part"), change.get("after"))
    if do == "add" and to_all and _has_tables_to_choose(form, at):
        return _WHICH_TABLE
    plain = _with_place(form, dict(change))
    return plain if do == "replace" else _with_text(form, at, plain)


def _with_text(
    form: ArtifactForm, at: ArtifactAt, change: dict[str, JsonValue]
) -> JsonObject | str:
    """Take the words of a write or an add from `new`, where only that has them."""
    if change["do"] == "write" and "old" in change:
        return _OLD_IN_WRITE
    new = change.pop("new", None)
    # An empty one is a field filled in for nothing.
    if not isinstance(new, str) or not new or new == change.get("text"):
        return change
    if "text" in change:
        return _TWO_TEXTS.format(do=change["do"])
    if change["do"] == "write" and not _says_it_all(form, at, change.get("part"), new):
        return _ONLY_SOME
    return {**change, "text": new}


def _says_it_all(form: ArtifactForm, at: ArtifactAt, part: JsonValue, new: str) -> bool:
    """Say whether `new` is a whole text for what a write puts it in place of.

    A model that left out `old` means a few words by it, or only what is new. Read
    as the whole, they would take all the rest out.
    """
    scope = form.scope(at, part if isinstance(part, str) else None)
    if form.type == "sheet" and len(scope) == 1:
        # A row or a column keeps what its text leaves out.
        return True
    now = form.written(at, scope)
    if 2 * len("".join(new.split())) < len("".join(now.split())):
        return False
    if form.type == "whiteboard":
        return set(_BOX.findall(now)) <= set(_BOX.findall(new))
    if len(scope) == 1 and form.type != "page":
        return True
    there, given = _OPENING.match(now), _OPENING.match(new)
    if there is None or given is None or there[1] != given[1]:
        return False
    # A heading alone is most likely only the new heading.
    return not given[1].startswith("#") or "\n" in new.strip()


def _has_tables_to_choose(form: ArtifactForm, at: ArtifactAt) -> bool:
    return form.type == "sheet" and sum(part.parent is None for part in at.parts) > 1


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
