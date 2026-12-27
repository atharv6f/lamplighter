"""Works out what an Undo of a comment takes back. Pure."""

from lamplighter.ports import ArtifactComment, TakeBack


def left_to_take_back(comment: ArtifactComment) -> tuple[int, ...]:
    """Give the versions the comment made since its last Undo, newest first.

    One you replied to may have made several. They go together, since the
    later ones were made on top of the earlier.
    """
    found: list[int] = []
    for line in reversed(comment.lines):
        if line.state == "undone":
            break
        if line.state == "done" and line.landed_in is not None:
            found.append(line.landed_in)
    return tuple(found)


def undo_edits(versions: tuple[int, ...], up_to: int | None) -> tuple[TakeBack, ...]:
    """Give the edits that take these versions back, in the order given.

    What changed in the same places after a version, up to `up_to`, may be
    lost. None means that nothing may.
    """
    return tuple(TakeBack(each, max(each, up_to or 0)) for each in versions)
