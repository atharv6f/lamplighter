"""The paths a copy's wall keeps as they are, from the head's tree and the rules."""

import dataclasses

from lamplighter.ports import (
    LINK_MODE,
    MOST_FROZEN,
    MOST_LOCKED,
    FrozenPath,
    TestRules,
    TreeEntry,
    frozen_set,
    frozen_size_problem,
)
from tests.workspace_kit import CODE_RULES

COPY = "/copies/w1"
SCRATCH = "/scratch/w1"
# Always frozen, whatever the tree: the save's git folder, its pack's
# folder, the environment, and each runner file name.
ALWAYS = (
    FrozenPath("folder", f"{SCRATCH}/.save-git"),
    FrozenPath("folder", f"{SCRATCH}/.snapshot"),
    FrozenPath("folder", f"{SCRATCH}/venv"),
    FrozenPath("name", "conftest.py"),
    FrozenPath("name", "sitecustomize.py"),
    FrozenPath("name", "usercustomize.py"),
)


def blob(path: str) -> TreeEntry:
    return TreeEntry("100644", "blob", "a" * 40, path)


def folder(path: str) -> TreeEntry:
    return TreeEntry("040000", "tree", "b" * 40, path)


def link(path: str) -> TreeEntry:
    return TreeEntry(LINK_MODE, "blob", "c" * 40, path, "elsewhere")


def rules(*protected: str) -> TestRules:
    return dataclasses.replace(CODE_RULES, protected=protected, modules=())


def test_a_protected_folder_keeps_its_folders_and_locks_its_files() -> None:
    entries = [
        folder("tests"),
        blob("tests/test_prices.py"),
        folder("tests/data"),
        blob("tests/data/cart.json"),
        link("tests/latest"),
        blob("shop/prices.py"),
    ]
    found = frozen_set(entries, rules("tests"), COPY, SCRATCH)
    assert found == (
        FrozenPath("kept", f"{COPY}/tests"),
        FrozenPath("kept", f"{COPY}/tests/data"),
        FrozenPath("locked", f"{COPY}/tests/test_prices.py"),
        FrozenPath("locked", f"{COPY}/tests/data/cart.json"),
        FrozenPath("locked", f"{COPY}/tests/latest"),
        *ALWAYS,
    )


def test_a_protected_path_the_head_lacks_is_frozen_as_a_file() -> None:
    found = frozen_set([blob("shop/prices.py")], rules("config/"), COPY, SCRATCH)
    assert found == (FrozenPath("file", f"{COPY}/config"), *ALWAYS)


def test_a_protected_path_is_spelled_as_the_tree_spells_it() -> None:
    entries = [folder("Tests"), blob("Tests/test_prices.py"), blob("PyProject.toml")]
    found = frozen_set(entries, rules("tests", "pyproject.toml"), COPY, SCRATCH)
    assert found == (
        FrozenPath("kept", f"{COPY}/Tests"),
        FrozenPath("locked", f"{COPY}/Tests/test_prices.py"),
        FrozenPath("locked", f"{COPY}/PyProject.toml"),
        *ALWAYS,
    )


def test_a_folder_that_only_shares_a_start_is_not_inside() -> None:
    entries = [folder("tests"), folder("tests2"), blob("tests2/test_x.py")]
    found = frozen_set(entries, rules("tests"), COPY, SCRATCH)
    assert found == (FrozenPath("kept", f"{COPY}/tests"), *ALWAYS)


def test_the_module_a_command_runs_is_frozen_too() -> None:
    with_module = dataclasses.replace(CODE_RULES, protected=(), modules=("pytest",))
    found = frozen_set([], with_module, COPY, SCRATCH)
    assert found == (
        FrozenPath("file", f"{COPY}/pytest.py"),
        FrozenPath("file", f"{COPY}/pytest"),
        *ALWAYS,
    )


def test_a_path_two_rules_name_is_frozen_once() -> None:
    entries = [folder("tests"), blob("tests/test_prices.py")]
    found = frozen_set(entries, rules("tests", "tests/test_prices.py"), COPY, SCRATCH)
    assert found == (
        FrozenPath("kept", f"{COPY}/tests"),
        FrozenPath("locked", f"{COPY}/tests/test_prices.py"),
        *ALWAYS,
    )


def test_a_protected_file_the_head_has_is_locked_and_one_it_lacks_frozen() -> None:
    entries = [blob("pyproject.toml")]
    found = frozen_set(entries, rules("pyproject.toml", "setup.cfg"), COPY, SCRATCH)
    assert found == (
        FrozenPath("locked", f"{COPY}/pyproject.toml"),
        FrozenPath("file", f"{COPY}/setup.cfg"),
        *ALWAYS,
    )


def locked_files(count: int) -> list[FrozenPath]:
    return [FrozenPath("locked", f"{COPY}/tests/t{n}.py") for n in range(count)]


def kept_folders(count: int) -> list[FrozenPath]:
    return [FrozenPath("kept", f"{COPY}/tests/d{n}") for n in range(count)]


def test_locked_files_past_the_wall_profiles_limit_still_fit() -> None:
    # Locked files take no rule of the profile, so only the rest count there.
    fits = [*locked_files(MOST_LOCKED), *kept_folders(MOST_FROZEN)]
    assert frozen_size_problem(fits) is None


def test_more_locked_files_than_each_command_checks_are_refused() -> None:
    found = frozen_size_problem(locked_files(MOST_LOCKED + 1))
    assert found == "The protected paths hold more than 20,000 files."


def test_more_rules_than_a_wall_can_start_with_are_refused() -> None:
    found = frozen_size_problem([*locked_files(5), *kept_folders(MOST_FROZEN + 1)])
    assert found == (
        "The protected paths hold more than 1,000 folders"
        " and paths your repository lacks."
    )
