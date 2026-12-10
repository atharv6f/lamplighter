"""Builds a save of a bench trial's work folder from two of its listings.

The listing at the trial's start stands in for the base, and the listing
at a `run_tests` call for the save, so the tests check judges a trial's
change by the same rules as a copy's. The diff is written as git writes
one, with `a/` and `b/` paths and hunks, so the rules that read changed
lines read it as they read git's.
"""

import difflib
import hashlib
import json
import re
from collections.abc import Iterable, Sequence

from lamplighter.adapters.coding_tools.trial_listing import ListedFile
from lamplighter.ports import (
    LINK_MODE,
    ChangedFile,
    ChangeStatus,
    Snapshot,
    TreeEntry,
    is_plain_python,
    is_python_path,
    tree_problem,
)

# The most characters of diff text a save keeps, as the copy's save keeps
# at most 4 MiB of git's.
MOST_DIFF_CHARS = 4 * 1024 * 1024
# The lines of context around each hunk, as git shows.
_CONTEXT = 3
_HUNK_HEADER = re.compile(
    r"@@ -(?P<old>\d+)(?P<old_size>,\d+)? \+(?P<new>\d+)(?P<new_size>,\d+)? @@"
    r"(?P<rest>.*)",
    re.DOTALL,
)


def tree_entries(listed: Iterable[ListedFile]) -> tuple[TreeEntry, ...]:
    """Give the listing as a tree's entries, for the rules that read a base or a tree.

    An entry that is neither a file nor a link has no entry: it is the
    snapshot's problem instead.
    """
    return tuple(
        TreeEntry(_mode(item), "blob", _identity(item), item.path, item.target)
        for item in listed
        if item.kind in ("file", "link")
    )


def snapshot_of(base: Sequence[ListedFile], now: Sequence[ListedFile]) -> Snapshot:
    """Give the save that `now` is against `base`.

    A folder that holds an entry the harness could not read, or one that
    is no file and no link, or whose tree a copy's save would refuse, is
    a save with that problem and no commit.
    """
    problem = _problem(now)
    if problem is not None:
        return Snapshot(None, None, (), 0, 0, "", False, problem, ())
    old = {item.path: item for item in base}
    new = {item.path: item for item in now}
    changed = [
        path
        for path in sorted(old.keys() | new.keys())
        if _identity_of(old.get(path)) != _identity_of(new.get(path))
    ]
    files = tuple(_changed(old.get(path), new.get(path), path) for path in changed)
    diff = "".join(_diff(old.get(path), new.get(path), path) for path in changed)
    tree = listed_tree(now)
    return Snapshot(
        commit=tree,
        tree=tree,
        files=files,
        added=sum(file.added or 0 for file in files),
        removed=sum(file.removed or 0 for file in files),
        diff_text=diff[:MOST_DIFF_CHARS],
        diff_cut=len(diff) > MOST_DIFF_CHARS,
        problem=None,
        not_plain_python=tuple(
            path for path in changed if _not_plain_python(new.get(path))
        ),
    )


def _problem(now: Sequence[ListedFile]) -> str | None:
    odd = next((item for item in now if item.kind not in ("file", "link")), None)
    if odd is not None and odd.kind == "unreadable":
        return f"The harness could not read {odd.path} to save it."
    if odd is not None:
        return f"{odd.path} is neither a file nor a link, so it cannot be saved."
    return tree_problem(tree_entries(now))


def _mode(item: ListedFile) -> str:
    if item.kind == "link":
        return LINK_MODE
    return "100755" if item.executable else "100644"


def _identity(item: ListedFile) -> str:
    # What makes two entries the same: a file's content, or a link's target.
    if item.kind == "link":
        return hashlib.sha256(
            (item.target or "").encode("utf-8", "surrogateescape")
        ).hexdigest()
    return item.sha256


def _identity_of(item: ListedFile | None) -> tuple[str, str] | None:
    return None if item is None else (_mode(item), _identity(item))


def listed_tree(now: Sequence[ListedFile]) -> str:
    """Give the folder's own id: the hash of its entries, as a tree's id is."""
    entries = sorted((item.path, _mode(item), _identity(item)) for item in now)
    return hashlib.sha256(json.dumps(entries).encode()).hexdigest()


def _status(old: ListedFile | None, new: ListedFile | None) -> ChangeStatus:
    if old is None:
        return "added"
    if new is None:
        return "deleted"
    return "type_changed" if old.kind != new.kind else "modified"


def _changed(old: ListedFile | None, new: ListedFile | None, path: str) -> ChangedFile:
    added, removed = _counts(old, new)
    size = 0 if new is None else new.size
    return ChangedFile(path, _status(old, new), added, removed, size)


def _counts(
    old: ListedFile | None, new: ListedFile | None
) -> tuple[int | None, int | None]:
    # A binary has no lines, as git counts none for one.
    if _is_binary(old) or _is_binary(new):
        return None, None
    before, after = _lines(old), _lines(new)
    if before is None or after is None:
        # A text whose lines were not kept counts every line of each side
        # as changed: more than git counts, never fewer, so the cap on
        # lines refuses no change the copy's would let through.
        return _line_count(new), _line_count(old)
    head, tail = _same_ends(before, after)
    added = removed = 0
    matcher = difflib.SequenceMatcher(
        None, before[head : len(before) - tail], after[head : len(after) - tail]
    )
    for tag, old_from, old_to, new_from, new_to in matcher.get_opcodes():
        if tag != "equal":
            removed += old_to - old_from
            added += new_to - new_from
    return added, removed


def _same_ends(before: list[str], after: list[str]) -> tuple[int, int]:
    """Give how many lines both sides start with, and how many both end with.

    No hunk changes them, so the matcher is spared them: on a large file
    of lines that repeat, it took seconds where the change was one line.
    """
    most = min(len(before), len(after))
    head = 0
    while head < most and before[head] == after[head]:
        head += 1
    tail = 0
    while tail < most - head and before[-1 - tail] == after[-1 - tail]:
        tail += 1
    return head, tail


def _is_binary(item: ListedFile | None) -> bool:
    return item is not None and item.kind == "file" and item.binary


def _line_count(item: ListedFile | None) -> int:
    if item is None:
        return 0
    return 1 if item.kind == "link" else item.lines


def _lines(item: ListedFile | None) -> list[str] | None:
    # A missing side has no lines, a link's one line is its target, and a
    # file with no text kept has none here.
    if item is None:
        return []
    if item.kind == "link":
        return [item.target or ""]
    if item.text is None:
        return None
    return item.text.splitlines(keepends=True)


def _diff(old: ListedFile | None, new: ListedFile | None, path: str) -> str:
    header = f"diff --git a/{path} b/{path}\n"
    before, after = _lines(old), _lines(new)
    # As git writes a binary, and a text whose lines were not kept.
    if _is_binary(old) or _is_binary(new) or before is None or after is None:
        return f"{header}Binary files a/{path} and b/{path} differ\n"
    before, after = _ended(before), _ended(after)
    # The diff of the lines between the ends both sides share, with the
    # context a hunk shows, then each hunk's line numbers moved to the
    # whole file's.
    head, tail = _same_ends(before, after)
    start, cut = max(head - _CONTEXT, 0), max(tail - _CONTEXT, 0)
    hunks = difflib.unified_diff(
        before[start : len(before) - cut],
        after[start : len(after) - cut],
        "/dev/null" if old is None else f"a/{path}",
        "/dev/null" if new is None else f"b/{path}",
        n=_CONTEXT,
    )
    return header + "".join(_moved(line, start) for line in hunks)


def _moved(line: str, by: int) -> str:
    # A hunk's header names its first line on each side; every other line
    # of a hunk starts with a space, a plus or a minus.
    found = _HUNK_HEADER.match(line)
    if found is None or by == 0:
        return line
    old, new = int(found["old"]) + by, int(found["new"]) + by
    return f"@@ -{old}{found['old_size']} +{new}{found['new_size']} @@{found['rest']}"


def _ended(lines: list[str]) -> list[str]:
    # The diff is read line by line, so a last line without its newline
    # gets one, as git's marks it with a note on a line of its own.
    if lines and not lines[-1].endswith("\n"):
        return [*lines[:-1], lines[-1] + "\n\\ No newline at end of file\n"]
    return lines


def _not_plain_python(item: ListedFile | None) -> bool:
    # A link at a Python path runs what it leads to, which the diff does
    # not show, and a Python file that is not plain UTF-8 may not read as
    # shown. Neither has text kept.
    if item is None or not is_python_path(item.path):
        return False
    if item.text is None:
        return True
    return not is_plain_python(item.text.encode("utf-8"))
