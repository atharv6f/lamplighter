"""What a task's [metadata] says about the session its trial runs in."""

import pytest

from lamplighter.bench import ReviewSession, TaskSession, task_session
from lamplighter.bench.task_session import session_metadata

CODE = {
    "session": "code",
    "test_command": ["python", "-m", "unittest", "-q"],
    "protected": ["tests"],
}
REVIEW: dict[str, object] = {"session": "review", "head_is_own": False}


def test_a_task_with_no_session_runs_as_a_chat() -> None:
    assert task_session({"group": "files"}) is None


def test_a_code_task_has_its_command_and_protected_paths() -> None:
    assert task_session(CODE) == TaskSession(
        ("python", "-m", "unittest", "-q"), ("tests",)
    )


@pytest.mark.parametrize("own", [True, False])
def test_a_review_task_says_whose_head_it_reviews(own: bool) -> None:
    assert task_session({**REVIEW, "head_is_own": own}) == ReviewSession(own)


@pytest.mark.parametrize("metadata", [CODE, REVIEW])
def test_the_metadata_of_a_session_is_what_task_toml_held(
    metadata: dict[str, object],
) -> None:
    session = task_session(metadata)
    assert isinstance(session, TaskSession | ReviewSession)
    assert session_metadata(session) == metadata


def test_no_session_has_no_metadata() -> None:
    assert session_metadata(None) == {}


@pytest.mark.parametrize(
    ("changed", "word"),
    [
        ({"session": "chat"}, "neither code nor review"),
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


@pytest.mark.parametrize("own", [None, "yes", 1])
def test_a_review_session_needs_a_true_or_false_head(own: object) -> None:
    metadata = dict(REVIEW)
    if own is None:
        del metadata["head_is_own"]
    else:
        metadata["head_is_own"] = own
    said = task_session(metadata)
    assert isinstance(said, str)
    assert "head_is_own" in said
