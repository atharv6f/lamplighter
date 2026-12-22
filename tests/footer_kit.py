"""How a reply looks with the footer the end of a run puts under it."""


def passed_in_copy(text: str, workspace_id: str) -> str:
    """Give a reply as it is shown when its run passed and left its copy as it was."""
    line = (
        f"[Workspace {workspace_id}: 0 files, +0 -0. Tests: not run on this snapshot.]"
    )
    return f"{text}\n\n{line}"
