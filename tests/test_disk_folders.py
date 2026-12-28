"""Which folders of the Mac may be opened, and which open one a path lies in."""

import pytest

from lamplighter.core.disk_folders import (
    HIDDEN,
    HIDDEN_INSIDE,
    LAMPLIGHTERS_OWN,
    OUTSIDE_HOME,
    TOO_WIDE,
    WORK_FOLDER,
    Places,
    below,
    closed_with,
    folder_asked,
    folder_of,
    replaced_by,
    same_place,
    spelled_as,
    whole_path,
    why_kept_closed,
    why_not_opened,
)
from lamplighter.ports import DiskFolder, FolderAccess

PLACES = Places(
    home="/Users/mira",
    work="/Users/mira/Lamplighter",
    closed=("/Users/mira/.lamplighter", "/Users/mira/Code/lamp"),
)


def opened(path: str, access: FolderAccess = "read") -> DiskFolder:
    return DiskFolder(path, access, "2026-12-27T09:00:00.000Z")


@pytest.mark.parametrize(
    "path",
    [
        "/Users/mira/Documents",
        "/Users/mira/Documents/Taxes",
        "/Users/mira/Documents/Library",
        "/Volumes/Photos/2026",
    ],
)
def test_a_plain_folder_can_be_opened(path: str) -> None:
    assert why_not_opened(path, PLACES) is None


@pytest.mark.parametrize(
    ("path", "why"),
    [
        ("/", TOO_WIDE),
        ("/Users", TOO_WIDE),
        ("/Users/mira", TOO_WIDE),
        ("/users/MIRA", TOO_WIDE),
        ("/Volumes", TOO_WIDE),
        ("/Volumes/Photos", TOO_WIDE),
        ("/etc", OUTSIDE_HOME),
        ("/Users/tom/Documents", OUTSIDE_HOME),
        ("/Users/mira/Library", HIDDEN),
        ("/Users/mira/library/Mail", HIDDEN),
        ("/Users/mira/.ssh", HIDDEN),
        ("/Users/mira/Documents/app/.git", HIDDEN),
        # A copy of a Mac on another disk.
        ("/Volumes/Backup/2026/Users/mira/library/Keychains", HIDDEN),
        ("/Users/mira/.lamplighter/blobs", LAMPLIGHTERS_OWN),
        # A yes to a folder is a yes to all in it, so one that holds a closed
        # folder is closed too.
        ("/Users/mira/Code", LAMPLIGHTERS_OWN),
        ("/Users/mira/code/LAMP", LAMPLIGHTERS_OWN),
        ("/Users/mira/Lamplighter", WORK_FOLDER),
        ("/Users/mira/Lamplighter/notes", WORK_FOLDER),
    ],
)
def test_a_folder_that_holds_too_much_or_a_secret_cannot(path: str, why: str) -> None:
    assert why_not_opened(path, PLACES) == why


@pytest.mark.parametrize(
    ("given", "whole"),
    [
        ("~/Documents/", "/Users/mira/Documents"),
        ("~", "/Users/mira"),
        ("/Users/mira/Documents/../.ssh", "/Users/mira/.ssh"),
        ("/a//b/./c", "/a/b/c"),
        ("Documents", None),
        ("~tom/Documents", None),
        ("/a\0b", None),
    ],
)
def test_a_path_is_made_whole_or_refused(given: str, whole: str | None) -> None:
    assert whole_path(given, "/Users/mira") == whole


def test_a_path_lies_in_the_innermost_open_folder() -> None:
    outer, inner = opened("/Users/mira/Docs"), opened("/Users/mira/Docs/Tax")
    assert folder_of("/Users/mira/Docs/Tax/a.txt", [inner, outer]) == inner
    assert folder_of("/Users/mira/Docs/a.txt", [inner, outer]) == outer
    assert folder_of("/Users/mira/Docs", [outer]) == outer
    # A longer name that starts the same is another folder.
    assert folder_of("/Users/mira/Docs2/a.txt", [outer]) is None


def test_a_path_in_another_spelling_is_the_same_place() -> None:
    # A Mac's disk takes both cases, and both forms of an accent, as one name.
    folder = opened("/Users/mira/Café")
    path = "/users/mira/cafe\u0301/Menu.txt"
    assert folder_of(path, [folder]) == folder
    assert below(path, folder) == "Menu.txt"
    assert spelled_as(path, folder) == "/Users/mira/Café/Menu.txt"
    assert spelled_as("/Users/mira/Café", folder) == "/Users/mira/Café"


def test_only_a_folders_question_opens_a_folder() -> None:
    assert folder_asked({"folder": "/a", "access": "read"}) == ("/a", "read")
    assert folder_asked({"folder": "/a", "access": "change"}) == ("/a", "change")
    for whole in (None, {}, {"folder": "/a"}, {"folder": "/a", "access": "all"}, "x"):
        assert folder_asked(whole) is None


@pytest.mark.parametrize(
    ("path", "why"),
    [
        ("/Volumes/Old/a.txt", None),
        ("/Volumes/Old/app/.env", HIDDEN_INSIDE),
        ("/Volumes/Old/.git/config", HIDDEN_INSIDE),
        ("/Volumes/Old/Users/mira/Library/Keychains/k", HIDDEN_INSIDE),
        ("/Volumes/Old/Users/mira/Documents/Library/k", None),
    ],
)
def test_what_is_hidden_stays_closed_in_an_open_folder(
    path: str, why: str | None
) -> None:
    assert why_kept_closed(path, opened("/Volumes/Old")) == why


def test_a_yes_takes_the_place_of_what_gives_no_more() -> None:
    around = opened("/Users/mira/Docs", "change")
    read, change = (
        opened("/Users/mira/Docs/Tax"),
        opened("/Users/mira/Docs/Post", "change"),
    )
    beside = opened("/Users/mira/Docs2")
    now = [read, change, beside]
    assert replaced_by(around, now) == (read.path, change.path)
    # One to read leaves what you opened to change before.
    assert replaced_by(opened(around.path), now) == (read.path,)
    # The same folder in another spelling is one folder, and the newest yes counts.
    assert replaced_by(opened("/users/mira/docs/POST"), now) == (change.path,)
    assert replaced_by(read, [around]) == ()


def test_a_closed_folder_takes_those_around_and_in_it_along() -> None:
    around, tax = opened("/Users/mira/Docs", "change"), opened("/Users/mira/Docs/Tax")
    post, beside = opened("/Users/mira/Docs/Post"), opened("/Users/mira/Docs2")
    now = [around, tax, post, beside]
    assert closed_with(tax.path, now) == (around.path, tax.path)
    assert closed_with(around.path, now) == (around.path, tax.path, post.path)


def test_two_spellings_are_one_place() -> None:
    assert same_place("/Users/mira/Tax", "/users/MIRA/tax/")
    assert not same_place("/Users/mira/Tax", "/Users/mira")
