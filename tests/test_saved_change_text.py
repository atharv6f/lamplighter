"""The part of a question that shows a saved copy: paths first, then the diff."""

import pytest

from lamplighter.core.question import MOST_SUMMARY_CHARS
from lamplighter.core.run_view import SavedCopy
from lamplighter.core.saved_change_text import (
    MARK_NOTE,
    MOST_DIFF_LINES,
    MOST_LINE_CHARS,
    saved_change_text,
)
from lamplighter.ports import ChangedFile

COMMIT = "c" * 40
TARGET = "https://github.com/example/shop.git lamplighter/w1"
ROOM = MOST_SUMMARY_CHARS


def changed(path: str, added: int | None = 1, removed: int | None = 0) -> ChangedFile:
    return ChangedFile(path, "modified", added, removed, 10)


def saved(*files: ChangedFile, count: int | None = None) -> SavedCopy:
    added = sum(file.added or 0 for file in files)
    removed = sum(file.removed or 0 for file in files)
    total = len(files) if count is None else count
    return SavedCopy(
        "w1", COMMIT, "t" * 40, files, total, added, removed, None, None, None
    )


def lines_of(
    copy: SavedCopy,
    diff: str | None = None,
    room: int = ROOM,
    runners: tuple[str, ...] = (),
) -> list[str]:
    return saved_change_text(copy, TARGET, diff, runners, room).splitlines()


def test_the_save_shows_its_target_commit_and_each_path_with_its_counts() -> None:
    files = (
        changed("shop/sale.py", 3, 1),
        ChangedFile("logo.png", "added", None, None, 2048),
        ChangedFile("old.py", "deleted", 0, 4, 0),
    )
    assert lines_of(saved(*files)) == [
        f"  target: {TARGET}",
        f"  saved copy: {COMMIT}",
        "  changed: 3 paths, +3 -5",
        "    shop/sale.py +3 -1",
        "    logo.png binary, 2048 bytes",
        "    old.py deleted",
    ]


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/ci.yml",
        "docs/.VSCode/settings.json",
        ".idea/run.xml",
        ".devcontainer/devcontainer.json",
        "sub/.gitattributes",
        ".gitmodules",
        ".pre-commit-config.yaml",
        "web/.envrc",
        "MAKEFILE",
        "tools/setup.py",
        "noxfile.py",
        "pyproject.toml",
        "conftest.py",
        "shop/hook.pth",
    ],
)
def test_a_path_that_can_run_code_or_change_the_diff_is_marked(path: str) -> None:
    lines = lines_of(
        saved(changed("shop/sale.py"), changed(path)), runners=("conftest.py",)
    )
    assert lines[3] == MARK_NOTE
    assert lines[4:] == ["    shop/sale.py +1 -0", f"  ! {path} +1 -0"]


def test_no_note_comes_when_no_path_is_marked() -> None:
    assert MARK_NOTE not in lines_of(
        saved(changed("shop/sale.py"), changed("github/x.py"))
    )


def test_a_hidden_character_in_a_path_shows_as_an_escape() -> None:
    lines = lines_of(saved(changed("shop/‮sale.py")))
    assert lines[3] == "    shop/\\u202esale.py +1 -0"


def test_the_diff_shows_its_first_lines_each_cut_and_escaped() -> None:
    long = "+" + "x" * 300
    diff = "\n".join([long, "+tab\there​", *(f"+line {n}" for n in range(60))])
    lines = lines_of(saved(changed("a.py")), diff)
    shown = lines[lines.index("  diff:") + 1 :]
    assert len(shown) == MOST_DIFF_LINES
    assert len(shown[0]) == len("    ") + MOST_LINE_CHARS
    assert shown[0].endswith("x...")
    assert shown[1] == "    +tab\\there\\u200b"
    assert shown[-1] == f"    +line {MOST_DIFF_LINES - 3}"


def test_paths_come_first_and_the_diff_only_while_it_fits() -> None:
    diff = "\n".join(f"+line {n}" for n in range(40))
    full = lines_of(saved(changed("a.py")), diff)
    head = "\n".join(full[:5])
    # Room for the paths, the diff's heading and two lines of it.
    room = len(head) + len("\n  diff:") + 2 * len("\n    +line 0") + 30
    cut = lines_of(saved(changed("a.py")), diff, room)
    assert cut[:4] == full[:4]
    assert "  diff:" in cut
    assert len("\n".join(cut)) <= room


def test_paths_that_do_not_fit_are_counted_and_no_diff_comes() -> None:
    files = tuple(changed(f"shop/file_{n:03}.py") for n in range(300))
    lines = lines_of(saved(*files), "+x", room=2_000)
    assert "  diff:" not in lines
    assert lines[-1].startswith("    and ")
    shown = [line for line in lines if line.startswith("    shop/")]
    assert lines[-1] == f"    and {300 - len(shown)} paths more, not shown or marked"
    assert len("\n".join(lines)) <= 2_000


def test_paths_the_save_did_not_list_are_counted() -> None:
    lines = lines_of(saved(changed("a.py"), count=250), "+x")
    assert lines[-1] == "    and 249 paths more, not shown or marked"
    assert "  diff:" not in lines


def test_a_diff_line_is_split_only_where_git_ends_a_line() -> None:
    diff = "+a = 1\u2028import os\n+b\x0cc\n+d\re\n+f\x1cg\x85h\n"
    lines = lines_of(saved(changed("a.py")), diff)
    assert lines[lines.index("  diff:") + 1 :] == [
        "    +a = 1\\u2028import os",
        "    +b\\x0cc",
        "    +d\\re",
        "    +f\\x1cg\\x85h",
    ]
