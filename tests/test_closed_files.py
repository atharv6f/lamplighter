"""Which files a message names, and how many paths a run is closed to."""

import pytest

from lamplighter.core import closed_files
from lamplighter.core.closed_files import in_few, is_named
from lamplighter.ports import FileKeptHere

WORK = "/Users/nina/Lamp"


def file(name: str) -> FileKeptHere:
    return FileKeptHere(f"{WORK}/{name}", name, "sess-kept")


@pytest.mark.parametrize(
    "text",
    [
        "notes.md",
        "Read notes.md.",
        "Read `notes.md`, then sum it up",
        "what does Notes.MD say?",
        "(notes.md)",
        "shop/notes.md please",
        "./shop/notes.md",
        "~/Lamp/shop/notes.md",
        f"open {WORK}/shop/notes.md",
        "use shop/ for this",
        "look in the shop folder",
        "the folder “shop” has it",
    ],
)
def test_a_message_names_a_file(text: str) -> None:
    assert is_named(f"{WORK}/shop/notes.md", (text,))


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Make some notes about the shop",
        "my-notes.md",
        "notes.md.bak",
        "notes.mdx",
        "other/notes.md",
        "shop/plan.md",
        "the workshop folder",
        "a shop, a folder",
    ],
)
def test_a_message_that_only_comes_close_names_no_file(text: str) -> None:
    assert not is_named(f"{WORK}/shop/notes.md", (text,))


def test_a_name_that_may_be_any_word_needs_the_word_file_beside_it() -> None:
    draft = f"{WORK}/draft"
    assert not is_named(draft, ("Draft a letter to Jo",))
    assert is_named(draft, ("Read the file draft",))
    assert is_named(draft, ("Read the 'draft' file",))


def test_a_name_with_spaces_and_signs_is_taken_as_it_is() -> None:
    path = f"{WORK}/Tax (2026) a+b.md"
    assert is_named(path, ("read Tax (2026) a+b.md now",))
    assert not is_named(path, ("read Tax (2026) aab.md now",))


def test_a_few_files_are_closed_one_by_one_and_a_git_folder_whole() -> None:
    files = [file("a.md"), file("shop/.git/index"), file("shop/.git/logs/HEAD")]
    closed = in_few(files)
    assert [each.path for each in closed] == [f"{WORK}/a.md", f"{WORK}/shop/.git"]
    assert [each.name for each in closed] == ["a.md", "shop/.git/"]


def test_many_files_close_the_innermost_folder_that_is_enough(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(closed_files, "MOST_CLOSED", 4)
    parts = [file(f"shop/parts/{number}/x.js") for number in range(5)]
    closed = in_few([file("a.md"), file("shop/b.md"), *parts])
    assert [each.name for each in closed] == ["a.md", "shop/b.md", "shop/parts/"]
    # Two folders, when closing one alone is not enough.
    more = [file(f"yard/{number}.md") for number in range(5)]
    closed = in_few([file("a.md"), *parts, *more])
    assert [each.name for each in closed] == ["a.md", "shop/parts/", "yard/"]


def test_files_right_in_the_work_folder_close_no_folder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(closed_files, "MOST_CLOSED", 2)
    assert len(in_few([file(f"{number}.md") for number in range(5)])) == 5
