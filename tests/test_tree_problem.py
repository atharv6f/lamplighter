"""The rules a copy's tree must pass before it leaves the stage, and path keys."""

import dataclasses

import pytest

from lamplighter.ports import (
    LINK_MODE,
    NESTED_MODE,
    TreeEntry,
    is_above,
    is_runner_name,
    is_under,
    name_key,
    protected_paths,
    tree_problem,
)
from tests.workspace_kit import CODE_RULES


def blob(path: str) -> TreeEntry:
    return TreeEntry("100644", "blob", "a" * 40, path)


def folder(path: str) -> TreeEntry:
    return TreeEntry("040000", "tree", "b" * 40, path)


def link(path: str, target: str) -> TreeEntry:
    return TreeEntry(LINK_MODE, "blob", "c" * 40, path, target)


FINE = [folder("shop"), blob("shop/prices.py"), folder("tests"), blob("tests/t.py")]


def test_a_plain_tree_passes() -> None:
    assert tree_problem(FINE) is None


def test_a_link_that_stays_inside_passes() -> None:
    entries = [*FINE, link("shop/latest.py", "prices.py"), link("up", "shop/../tests")]
    assert tree_problem(entries) is None


def test_a_nested_repository_is_refused() -> None:
    nested = TreeEntry(NESTED_MODE, "commit", "d" * 40, "vendor/lib")
    assert tree_problem([*FINE, nested]) == (
        "The tree holds a nested repository at vendor/lib."
    )


@pytest.mark.parametrize("path", ["shop//prices.py", "shop/./prices.py", "../up.py"])
def test_a_path_with_an_empty_dot_or_dot_dot_part_is_refused(path: str) -> None:
    assert tree_problem([*FINE, blob(path)]) == (
        f"The tree holds the path {path}, which is not allowed."
    )


@pytest.mark.parametrize(
    ("path", "shown"),
    [
        (".git/config", ".git/config"),
        ("shop/.GIT/hooks/pre-commit", "shop/.GIT/hooks/pre-commit"),
        # The marks git leaves out of a name when it compares it with .git.
        (".g‌it/config", ".g⟨U+200C⟩it/config"),
        ("﻿.git/config", "⟨U+FEFF⟩.git/config"),
    ],
)
def test_a_dot_git_name_in_any_case_or_with_ignored_marks_is_refused(
    path: str, shown: str
) -> None:
    assert (
        tree_problem([*FINE, blob(path)]) == f"The tree holds a .git name at {shown}."
    )


def test_a_name_that_only_starts_with_dot_git_passes() -> None:
    assert tree_problem([*FINE, blob(".gitignore"), blob("shop/.github")]) is None


def test_a_link_to_the_top_of_the_tree_passes() -> None:
    assert tree_problem([*FINE, link("shop/top", "..")]) is None


@pytest.mark.parametrize(
    "target", ["/etc/passwd", "../../outside", "../shop/../../x", "../tests/../.."]
)
def test_a_link_whose_text_leaves_the_tree_is_refused(target: str) -> None:
    # The link is in shop, so one .. is the top of the tree, and two above it.
    assert tree_problem([*FINE, link("shop/out", target)]) == (
        "The tree holds a link that leaves it at shop/out."
    )


def test_a_pair_of_links_that_leave_only_when_followed_is_refused() -> None:
    # Each target stays inside as text: d is the top, and d/.. is above it.
    entries = [*FINE, link("d", "."), link("e", "d/..")]
    assert tree_problem(entries) == "The tree holds a link that leaves it at e."


def test_a_link_through_a_link_to_a_folder_below_is_followed_from_its_folder() -> None:
    # shop/up is the top, so shop/up/tests is a folder of the tree.
    entries = [*FINE, link("shop/up", ".."), link("shop/near", "up/tests")]
    assert tree_problem(entries) is None
    far = [*FINE, link("shop/up", ".."), link("shop/far", "up/../..")]
    assert tree_problem(far) == "The tree holds a link that leaves it at shop/far."


def test_a_link_through_a_link_to_an_absolute_path_is_named_itself() -> None:
    # The entries come sorted, so the link that goes through is met first.
    entries = [*FINE, link("a/via", "../root/etc"), link("root", "/")]
    assert tree_problem(entries) == "The tree holds a link that leaves it at a/via."


def chain(length: int) -> list[TreeEntry]:
    """Links l0 to the last, each to the next, and the last to a file."""
    links = [link(f"l{n}", f"l{n + 1}") for n in range(length - 1)]
    return [*FINE, *links, link(f"l{length - 1}", "shop/prices.py")]


def test_a_link_followed_through_forty_links_passes_and_through_more_is_refused() -> (
    None
):
    assert tree_problem(chain(41)) is None
    assert tree_problem(chain(42)) == "The tree holds a link that leaves it at l0."


def test_a_loop_of_links_is_refused() -> None:
    entries = [*FINE, link("a", "b"), link("b", "a")]
    assert tree_problem(entries) == "The tree holds a link that leaves it at a."


def test_two_names_for_one_file_on_a_mac_are_refused() -> None:
    assert tree_problem([*FINE, blob("shop/Prices.py")]) == (
        "The tree holds two names for one file on a Mac:"
        " shop/prices.py and shop/Prices.py."
    )


def test_two_ways_to_write_one_accented_name_are_refused() -> None:
    composed, decomposed = "café.txt", "café.txt"
    problem = tree_problem([blob(composed), blob(decomposed)])
    assert problem is not None and problem.startswith("The tree holds two names")


@pytest.mark.parametrize(
    ("path", "shown"),
    [
        ("shop/a\nb.py", "shop/a⟨U+000A⟩b.py"),
        ("shop/a\tb.py", "shop/a⟨U+0009⟩b.py"),
        ("shop/a\x7fb.py", "shop/a⟨U+007F⟩b.py"),
        ("shop/a\x01b.py", "shop/a⟨U+0001⟩b.py"),
    ],
)
def test_a_path_with_a_control_byte_is_refused(path: str, shown: str) -> None:
    assert tree_problem([*FINE, blob(path)]) == (
        f"The tree holds a path that cannot be written safely: {shown}."
    )


def test_a_path_over_the_most_bytes_is_refused_and_shown_cut() -> None:
    long = "shop/" + "/".join(["a" * 99] * 40) + "/" + "a" * 92
    assert len(long) == 4_097
    problem = tree_problem([*FINE, blob(long)])
    assert problem == (
        f"The tree holds a path that cannot be written safely: {long[:300]}…."
    )
    assert tree_problem([*FINE, blob(long[:-1])]) is None


def test_a_name_over_the_most_bytes_a_mac_takes_is_refused() -> None:
    assert tree_problem([*FINE, blob("shop/" + "a" * 255)]) is None
    long = "shop/" + "é" * 128
    assert tree_problem([*FINE, blob(long)]) == (
        f"The tree holds a path that cannot be written safely: {long}."
    )


def test_a_path_that_is_not_utf8_is_refused_with_its_byte_shown() -> None:
    raw = b"shop/caf\xe9.py".decode("utf-8", "surrogateescape")
    problem = tree_problem([*FINE, blob(raw)])
    assert problem == (
        "The tree holds a path that cannot be written safely: shop/caf⟨U+DCE9⟩.py."
    )


def test_the_notes_folder_is_refused_in_any_case() -> None:
    for top in (".lamplighter/notes.md", ".Lamplighter"):
        assert tree_problem([*FINE, blob(top)]) == (
            "The tree holds the notes folder .lamplighter."
        )
    assert tree_problem([*FINE, blob("shop/.lamplighter")]) is None


def test_the_first_rule_that_holds_gives_the_reason() -> None:
    nested = TreeEntry(NESTED_MODE, "commit", "d" * 40, "vendor/lib")
    entries = [*FINE, blob(".lamplighter/x"), blob(".git/x"), nested]
    assert tree_problem(entries) == (
        "The tree holds a nested repository at vendor/lib."
    )


def test_a_hidden_character_in_a_reason_is_shown() -> None:
    nested = TreeEntry(NESTED_MODE, "commit", "d" * 40, "vendor/‮lib")
    assert tree_problem([nested]) == (
        "The tree holds a nested repository at vendor/⟨U+202E⟩lib."
    )


def test_a_name_key_folds_case_and_the_ways_to_write_one_letter() -> None:
    assert name_key("Café") == name_key("CAFÉ") == name_key("café")
    assert name_key("Tests") != name_key("Test")
    # Folding can make a letter that NFD then splits: the key is stable.
    assert name_key(name_key("ǰ")) == name_key("ǰ")


def test_a_path_is_under_a_protected_one_in_any_case() -> None:
    assert is_under("Tests/t.py", "tests")
    assert is_under("tests/t.py", "tests/")
    assert is_under("tests", "TESTS")
    assert not is_under("tests_old/t.py", "tests")
    assert not is_under("shop/tests/t.py", "tests")


def test_a_folder_a_protected_path_lies_in_is_above_it() -> None:
    assert is_above("Config", "config/settings.toml")
    assert is_above("a/b", "a/b/c/d.toml")
    assert not is_above("config/settings.toml", "config/settings.toml")
    assert not is_above("conf", "config/settings.toml")
    assert not is_above("config/other.toml", "config/settings.toml")


def test_a_runner_name_matches_in_any_case() -> None:
    assert is_runner_name("ConfTest.py", CODE_RULES.runner_files)
    assert not is_runner_name("conftest.pyc", CODE_RULES.runner_files)


def test_each_module_run_with_dash_m_protects_its_file_and_folder() -> None:
    rules = dataclasses.replace(CODE_RULES, modules=("pytest", "unittest.main"))
    assert protected_paths(rules) == (
        "tests",
        "pyproject.toml",
        "pytest.py",
        "pytest",
        "unittest.py",
        "unittest",
    )
