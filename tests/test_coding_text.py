"""The system text a coding session's model reads about its copy."""

import dataclasses

from lamplighter.core.coding_text import coding_text, job_coding_text
from tests.test_coding_spec import HANDLE
from tests.workspace_kit import CODE_RULES


def test_the_text_names_the_copy_its_branch_and_its_short_base() -> None:
    handle = dataclasses.replace(HANDLE, base="fedcba987654" + "3" * 28)
    text = coding_text(handle, CODE_RULES)
    assert text.startswith(
        "You are working in a copy of the repository shop, on the branch"
        " lamplighter/w0123456789abcdef, started from fedcba987654."
    )
    assert "fedcba9876543" not in text


def test_only_a_job_is_asked_for_the_notes_its_next_run_reads() -> None:
    notes = ".lamplighter/progress.md and .lamplighter/todo.json"
    assert notes in job_coding_text(HANDLE, CODE_RULES)
    # A chat may only ask what the repository does, and it has no next run.
    assert ".lamplighter/" not in coding_text(HANDLE, CODE_RULES)


def test_both_texts_ask_for_general_solutions() -> None:
    assert "Never special-case a test" in job_coding_text(HANDLE, CODE_RULES)
    assert "When you change code, write general solutions: never special-case" in (
        coding_text(HANDLE, CODE_RULES)
    )


def test_the_text_lists_the_protected_paths_and_the_modules() -> None:
    text = coding_text(HANDLE, CODE_RULES)
    assert "These paths are protected: tests, pyproject.toml, pytest.py, pytest." in (
        text
    )


def test_only_a_protected_folder_the_copy_has_is_open_for_new_files() -> None:
    text = coding_text(HANDLE, CODE_RULES)
    assert "you may add new files in tests," in text
    # With no kept folder, as when the base has no tests folder, the wall
    # freezes the path whole, and the text must not invite a new file there.
    no_folder = dataclasses.replace(HANDLE, frozen=HANDLE.frozen[1:])
    assert "you may add new files" not in coding_text(no_folder, CODE_RULES)


def test_the_text_names_the_runner_files_made_nowhere() -> None:
    text = coding_text(HANDLE, CODE_RULES)
    assert (
        "No file named conftest.py, sitecustomize.py, usercustomize.py may be"
        " made or changed anywhere"
    ) in text


def test_runner_files_alone_are_still_named() -> None:
    rules = dataclasses.replace(CODE_RULES, protected=(), modules=())
    text = coding_text(HANDLE, rules)
    assert "These paths are protected" not in text
    assert "No file named conftest.py" in text


def test_with_nothing_protected_the_text_says_nothing_of_it() -> None:
    open_rules = dataclasses.replace(
        CODE_RULES, protected=(), modules=(), runner_files=()
    )
    assert "protected" not in coding_text(HANDLE, open_rules)


def test_with_no_command_the_agent_is_asked_to_find_and_run_the_tests() -> None:
    unknown = dataclasses.replace(CODE_RULES, command=())
    asked = "After a change, find out how the repository runs its tests"
    assert asked in coding_text(HANDLE, unknown)
    assert asked not in coding_text(HANDLE, CODE_RULES)


def test_several_repositories_are_named_with_their_folders() -> None:
    several = dataclasses.replace(HANDLE, repo="made-up/catalogue+made-up/site")
    assert (
        "a copy of 2 repositories, each in its own folder (made-up/catalogue in"
        " catalogue/, made-up/site in site/), on the branch"
    ) in coding_text(several, CODE_RULES)
