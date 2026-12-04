"""Builds the part of a question that shows the saved copy a call will work on.

Pure. A call that saves the copy first, such as a push, works on that
save, so its question shows the save: what the call touches, each changed
path, and the first lines of the diff. Every value is escaped as the rest
of the question is, so a hidden character shows as an escape.
"""

from collections.abc import Iterable, Sequence

from lamplighter.core.question import escaped
from lamplighter.core.run_view import SavedCopy
from lamplighter.ports import ChangedFile, is_loadable, is_runner_name, name_key

# The most diff lines shown, and the most characters of each as shown.
MOST_DIFF_LINES = 40
MOST_LINE_CHARS = 200
# Folders and names whose files can run code on a machine that checks the
# branch out, or change how GitHub shows the diff, wherever they are.
_MARKED_FOLDERS = (".github", ".vscode", ".idea", ".devcontainer")
_MARKED_NAMES = (
    ".gitattributes",
    ".gitmodules",
    ".pre-commit-config.yaml",
    ".envrc",
    "makefile",
    "setup.py",
    "noxfile.py",
    "pyproject.toml",
)
MARK_NOTE = (
    "  A path marked ! can run code where the branch is checked out, or change"
    " how GitHub shows the diff."
)
_CUT = "..."
# Room kept for the line that counts the paths left out.
_MORE_ROOM = len("    and 1000000 paths more, not shown or marked") + 1


def saved_change_text(
    saved: SavedCopy,
    target: str,
    diff: str | None,
    runner_files: Sequence[str],
    room: int,
) -> str:
    """Give the lines that show `saved`, in at most `room` characters when it can.

    The paths come before the diff, and a path that does not fit is
    counted, so a cut keeps every path it can. The diff's lines come
    only while they fit. The head lines always come, so a save with more
    than fits still says what it is.
    """
    head = [
        f"  target: {escaped(target)}",
        f"  saved copy: {escaped(saved.commit or 'none')}",
        f"  changed: {_paths(saved.file_count)}, +{saved.added} -{saved.removed}",
    ]
    marked = [_is_marked(file.path, runner_files) for file in saved.files]
    if any(marked):
        head.append(MARK_NOTE)
    lines = _within(head, _path_lines(saved.files, marked), room - _MORE_ROOM)
    left_out = saved.file_count - (len(lines) - len(head))
    if left_out:
        # Said even when it does not fit, so the question is refused as too
        # long rather than shown hiding that paths were left out.
        lines.append(f"    and {_paths(left_out)} more, not shown or marked")
    elif diff:
        shown = _within(lines, _diff_lines(diff), room - len("  diff:") - 1)
        if len(shown) > len(lines):
            lines = [*lines, "  diff:", *shown[len(lines) :]]
    return "\n".join(lines)


def _paths(count: int) -> str:
    return "1 path" if count == 1 else f"{count} paths"


def _within(first: list[str], more: Iterable[str], room: int) -> list[str]:
    # `first`, then each line of `more` in order while all of them, each
    # with its newline, take at most `room` characters.
    lines = list(first)
    used = sum(len(line) + 1 for line in lines)
    for line in more:
        used += len(line) + 1
        if used > room:
            break
        lines.append(line)
    return lines


def _path_lines(files: Sequence[ChangedFile], marked: Sequence[bool]) -> list[str]:
    return [
        f"  {'!' if mark else ' '} {escaped(file.path)} {_counts(file)}"
        for file, mark in zip(files, marked, strict=True)
    ]


def _counts(file: ChangedFile) -> str:
    if file.status == "deleted":
        return "deleted"
    if file.added is None or file.removed is None:
        return f"binary, {file.size} bytes"
    return f"+{file.added} -{file.removed}"


def _diff_lines(diff: str) -> list[str]:
    # Split at git's line ends alone: Python's own split would also take a
    # form feed, a lone carriage return or a Unicode line break as an end
    # and drop it, hiding it where `escaped` would show it.
    lines = diff.removesuffix("\n").split("\n")
    shown = (escaped(line) for line in lines[:MOST_DIFF_LINES])
    return [f"    {_cut(line)}" for line in shown]


def _cut(line: str) -> str:
    if len(line) <= MOST_LINE_CHARS:
        return line
    return line[: MOST_LINE_CHARS - len(_CUT)] + _CUT


def _is_marked(path: str, runner_files: Sequence[str]) -> bool:
    # Compared as a Mac's disk compares names, so a case or a form of a
    # letter cannot slip past.
    *folders, name = path.split("/")
    return (
        any(name_key(folder) in _MARKED_FOLDERS for folder in folders)
        or name_key(name) in _MARKED_NAMES
        or is_runner_name(name, runner_files)
        or is_loadable(path)
    )
