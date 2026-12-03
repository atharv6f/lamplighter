"""The footer's line for a coding session's copy, from the run's newest save. Pure."""

from lamplighter.core.reply_footer import one_line
from lamplighter.core.run_view import SavedCopy

# No tests run in a copy yet, so no save has a verdict to name.
NO_TESTS = "Tests: not run on this snapshot."


def copy_line(saved: SavedCopy) -> str:
    """Give the copy's footer line: what the save holds, or why there is none.

    The reason a save failed is the workspace's own text, so it is made
    one line first, as every footer line built from outside text is.
    """
    # A failed save's message is shown even when empty, so it never reads
    # as a good one.
    reason = saved.failed if saved.failed is not None else saved.problem
    if reason is not None:
        why = one_line(reason).rstrip(".")
        said = f"not saved: {why}" if why else "not saved"
        return f"[Workspace {saved.workspace_id}: {said}.]"
    files = "1 file" if saved.file_count == 1 else f"{saved.file_count} files"
    counts = f"{files}, +{saved.added} -{saved.removed}"
    return f"[Workspace {saved.workspace_id}: {counts}. {NO_TESTS}]"
