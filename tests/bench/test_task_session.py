"""What a task's [metadata] says about the session its trial runs in."""

import pytest

from lamplighter.bench import TaskSession, task_session
from lamplighter.bench.task_session import session_metadata

CODE = {
    "session": "code",
    "test_command": ["python", "-m", "unittest", "-q"],
    "protected": ["tests"],
}


def test_a_task_with_no_session_runs_as_a_chat() -> None:
    assert task_session({"group": "files"}) is None


def test_a_code_task_has_its_command_and_protected_paths() -> None:
    assert task_session(CODE) == TaskSession(
        ("python", "-m", "unittest", "-q"), ("tests",)
    )


def test_the_metadata_of_a_session_is_what_task_toml_held() -> None:
    session = task_session(CODE)
    assert isinstance(session, TaskSession)
    assert session_metadata(session) == CODE


def test_no_session_has_no_metadata() -> None:
    assert session_metadata(None) == {}


@pytest.mark.parametrize(
    ("changed", "word"),
    [
        ({"session": "chat"}, "is not code"),
        ({"session": "review"}, "is not code"),
        ({"test_command": []}, "test_command"),
        ({"test_command": "python -m unittest"}, "test_command"),
        ({"test_command": ["python", 3]}, "test_command"),
        ({"test_command": ["x"] * 33}, "test_command"),
        ({"test_command": ["", "-m"]}, "empty string"),
        ({"protected": "tests"}, "protected"),
        ({"protected": ["t"] * 101}, "protected"),
        ({"protected": ["/app/tests"]}, "'/app/tests'"),
        ({"protected": ["../tests"]}, "'../tests'"),
        ({"protected": ["a/../tests"]}, "'a/../tests'"),
        ({"protected": [".git/hooks"]}, "'.git/hooks'"),
        ({"protected": [".GIT/hooks"]}, "'.GIT/hooks'"),
        ({"protected": ["."]}, "'.'"),
        ({"protected": ["./"]}, "'./'"),
        ({"protected": ["./tests"]}, "'./tests'"),
        ({"protected": [""]}, "''"),
    ],
)
def test_a_code_session_that_is_wrong_says_why(
    changed: dict[str, object], word: str
) -> None:
    said = task_session({**CODE, **changed})
    assert isinstance(said, str)
    assert word in said


def test_a_protected_folder_may_end_with_a_slash() -> None:
    session = task_session({**CODE, "protected": ["tests/"]})
    assert isinstance(session, TaskSession)
