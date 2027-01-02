"""What a command changed between two lists of a folder, and if it can be put back."""

from lamplighter.ports import JsonObject

NO_COPY = "it has no copy of what was there"
GIT = "it changed git's own files"
NOT_A_FILE = "it changed something that is not a file, a folder or a link"
NOT_KEPT = {
    "secret": "a file it changed holds a secret, so no copy was kept",
    "too_large": "a file it changed was too large to keep",
    "changing": "a file it changed was being written while it was copied",
}


def changed_paths(
    before: dict[str, JsonObject], after: dict[str, JsonObject]
) -> list[str]:
    """Give each path the command changed, in path order."""
    return sorted(
        path
        for path in before.keys() | after.keys()
        if _differ(before.get(path), after.get(path))
    )


def in_git(path: str) -> bool:
    """Say whether the path is one of git's own."""
    # Case is not compared, as macOS does not: `.GIT` is the same folder.
    return any(part.lower() == ".git" for part in path.split("/"))


def why_lost(
    changed: list[str], before: dict[str, JsonObject], after: dict[str, JsonObject]
) -> str | None:
    """Give the first reason a command's changes cannot be undone, or None."""
    if any(in_git(path) for path in changed):
        return GIT
    for path in changed:
        sides = (before.get(path), after.get(path))
        if any(side is not None and side.get("kind") == "other" for side in sides):
            return NOT_A_FILE
    for path in changed:
        old = before.get(path)
        if old is not None and old.get("kind") == "file" and old.get("kept") != "yes":
            return NOT_KEPT.get(str(old.get("kept")), NO_COPY)
    return None


def _differ(one: JsonObject | None, other: JsonObject | None) -> bool:
    """Say whether a command changed a path, comparing its two manifest entries.

    Two `other` entries never differ, so a pipe the command did not touch
    is not its change. `blob` and `kept` say how a copy was kept, and are
    not part of what the path is.
    """
    if one is None or other is None:
        return one is not other
    if one.get("kind") != other.get("kind"):
        return True
    fields = {"dir": ("mode",), "file": ("hash", "mode"), "link": ("to",)}
    return any(
        one.get(name) != other.get(name)
        for name in fields.get(str(one.get("kind")), ())
    )
