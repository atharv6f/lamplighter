"""What a task's task.toml says about the session its trial runs in, if any.

Most tasks run in the plain session a chat has. A `code` task runs as a
coding session does on its copy, with the visible tests' command and the
paths the agent may read and not change. A `review` task runs as a
review of a pull request does, whose head is the repository's own
branch or a fork's.
"""

import posixpath
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TypeGuard

from lamplighter.ports import name_key

MOST_COMMAND_PARTS = 32
MOST_PROTECTED = 100


@dataclass(frozen=True, slots=True)
class TaskSession:
    """The coding session a trial of a `code` task runs in.

    It has the command of the task's visible tests and its protected
    paths, relative to the work folder.
    """

    test_command: tuple[str, ...]
    protected: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ReviewSession:
    """The review session a trial of a `review` task runs in.

    `head_is_own` says whether the pull request's head is a branch of the
    repository's own, whose code a review may run, or a fork's.
    """

    head_is_own: bool


def task_session(
    metadata: Mapping[str, object],
) -> TaskSession | ReviewSession | None | str:
    """Give the session `[metadata]` names, None for none, or why it is wrong."""
    kind = metadata.get("session")
    if kind is None:
        return None
    if kind == "code":
        return _code_session(metadata)
    if kind == "review":
        return _review_session(metadata)
    return f"task.toml's session {kind!r} is neither code nor review."


def session_metadata(
    session: TaskSession | ReviewSession | None,
) -> dict[str, object]:
    """Give the `[metadata]` keys that name the session, as task.toml holds them."""
    if session is None:
        return {}
    if isinstance(session, ReviewSession):
        return {"session": "review", "head_is_own": session.head_is_own}
    return {
        "session": "code",
        "test_command": list(session.test_command),
        "protected": list(session.protected),
    }


def _code_session(metadata: Mapping[str, object]) -> TaskSession | str:
    command = metadata.get("test_command")
    if not _strings(command) or not 1 <= len(command) <= MOST_COMMAND_PARTS:
        return (
            "task.toml's test_command is not a list of 1 to"
            f" {MOST_COMMAND_PARTS} strings."
        )
    if not command[0]:
        return "task.toml's test_command starts with an empty string."
    protected = metadata.get("protected")
    if not _strings(protected) or len(protected) > MOST_PROTECTED:
        return f"task.toml's protected is not a list of at most {MOST_PROTECTED} paths."
    wrong = next((path for path in protected if not _is_inside(path)), None)
    if wrong is not None:
        return f"task.toml protects {wrong!r}, which is not a path inside /app."
    return TaskSession(tuple(command), tuple(protected))


def _review_session(metadata: Mapping[str, object]) -> ReviewSession | str:
    own = metadata.get("head_is_own")
    if not isinstance(own, bool):
        return "task.toml's review session needs head_is_own, true or false."
    return ReviewSession(own)


def _strings(value: object) -> TypeGuard[list[str]]:
    return isinstance(value, list) and all(
        isinstance(part, str)
        for part in value  # pyright: ignore[reportUnknownVariableType]
    )


def _is_inside(path: str) -> bool:
    # A relative path that names something in the work folder, as a
    # repository's protected paths must. `.` would name the folder
    # itself, which no protected path's rule matches. The disk folds
    # case, so `.GIT` is the `.git` folder.
    parts = [name_key(part) for part in path.rstrip("/").split("/")]
    return (
        bool(path)
        and not path.startswith("/")
        and not {".", "..", ".git"} & set(parts)
        and posixpath.normpath(path) == path.rstrip("/")
    )
