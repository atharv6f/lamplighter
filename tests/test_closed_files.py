"""Which files a message names, and how many paths a run is closed to."""

import time

import pytest

from lamplighter.core import closed_files
from lamplighter.core.closed_files import NamedFiles, in_few
from lamplighter.ports import FileKeptHere

WORK = "/Users/nina/Lamp"
SCRATCH = "/Users/nina/Library/Lamp"


def file(name: str) -> FileKeptHere:
    return FileKeptHere(f"{WORK}/{name}", name, "sess-kept", WORK)


def scratch(name: str) -> FileKeptHere:
    path = f"{SCRATCH}/{name}"
    return FileKeptHere(path, path, "sess-kept", SCRATCH)


def is_named(name: str, *texts: str) -> bool:
    return file(name) in NamedFiles(texts)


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
        "@notes.md",
        "**notes.md**",
        "../Lamp/shop/notes.md",
    ],
)
def test_a_message_names_a_file(text: str) -> None:
    assert is_named("shop/notes.md", text)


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
        # The folders above the work folder hold much more than this file.
        "Save it in the Lamp folder",
        "put it in ~/Lamp/ please",
        "look in my nina folder",
    ],
)
def test_a_message_that_only_comes_close_names_no_file(text: str) -> None:
    assert not is_named("shop/notes.md", text)


def test_a_name_that_may_be_any_word_needs_the_word_file_beside_it() -> None:
    draft = "draft"
    assert not is_named(draft, "Draft a letter to Jo")
    assert is_named(draft, "Read the file draft")
    assert is_named(draft, "Read the 'draft' file")


def test_a_name_with_spaces_and_signs_is_taken_as_it_is() -> None:
    path = "Tax (2026) a+b.md"
    assert is_named(path, "read Tax (2026) a+b.md now")
    assert not is_named(path, "read Tax (2026) aab.md now")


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


def test_a_folder_with_a_space_in_its_name_may_stand_in_front() -> None:
    assert is_named("My Stuff/draft", "read My Stuff/draft")
    assert is_named("My Stuff/draft", "look in My Stuff/ first")
    assert not is_named("My Stuff/draft", "read Stuff/draft")


def test_a_name_is_the_same_however_its_accents_are_written() -> None:
    assert is_named("caf\u00e9.md", "read cafe\u0301.md")
    assert is_named("cafe\u0301.md", "read CAF\u00c9.md")


def test_a_name_that_starts_with_a_dot_is_no_word() -> None:
    assert is_named(".env", "what is in .env")
    assert not is_named(".env", "what is in my.env")


def test_a_file_in_the_scratch_folder_is_named_by_itself_only() -> None:
    kept = scratch("home/out/report.md")
    assert kept in NamedFiles(("read report.md",))
    assert kept in NamedFiles((f"read {kept.path}",))
    for text in ("how big is my home folder?", "look in out/", "clear home/"):
        assert kept not in NamedFiles((text,))


def test_many_files_in_the_scratch_folder_close_their_folder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(closed_files, "MOST_CLOSED", 2)
    closed = in_few([scratch(f"home/.cache/{number}") for number in range(5)])
    assert [each.path for each in closed] == [f"{SCRATCH}/home/.cache"]
    assert [each.name for each in closed] == [f"{SCRATCH}/home/.cache/"]


def test_looking_for_thousands_of_names_is_quick() -> None:
    files = [file(f"node_modules/p{n}/lib/src/{n}/index.js") for n in range(5_000)]
    named = NamedFiles(("Build the page, then tell me what is in lib. " * 200,))
    began = time.perf_counter()
    assert not any(each in named for each in files)
    assert time.perf_counter() - began < 5
