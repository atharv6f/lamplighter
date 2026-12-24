"""The system text that tells a coding session's model about its copy. Pure."""

import os
from collections.abc import Sequence

from lamplighter.ports import (
    TestRules,
    WorkspaceHandle,
    folders_of,
    name_key,
    protected_paths,
)

# How much of the base commit's id the text shows, as git shortens one.
BASE_CHARS = 12
# The paragraph a job's run offered a reviewer reads after the text. It has no
# one to read its change before its reply, so it asks a fresh pair of eyes once.
REVIEW_ADVICE = (
    "Before your last reply, call review_change once and weigh what it says."
)


# What a run that no one watches is asked, after the line that names its copy.
# Its notes are all that a later run of the job knows of this one.
_JOB_ASKS = (
    "Start by reading .lamplighter/progress.md and .lamplighter/todo.json"
    " if they are there. Before your last reply, update them: what you"
    " did, what is left, and for each item in the todo list whether it"
    " passes.",
    "Write general solutions. Never special-case a test, and never return"
    " what a test expects instead of doing the work.",
)


# What a chat is asked. You may only want to know something of the repository,
# so each line says when it holds, and the chat itself is the notes.
_CHAT_ASK = (
    "When you change code, write general solutions: never special-case a test,"
    " and never return what a test expects instead of doing the work."
)


# What a run is asked when the harness knows no command for the tests.
_FIND_TESTS = (
    "After a change, find out how the repository runs its tests, from its README,"
    " its CI files or its build files. Run the ones your change touches with the"
    " shell, and say in the reply what you ran and what came of it. Commands"
    " in this copy have no network, so if the tests need something that is not"
    " installed, say so instead of guessing."
)


def coding_text(handle: WorkspaceHandle, rules: TestRules) -> str:
    """Give the text for a chat in the copy a handle names, under its rules.

    It names the copy, asks for general solutions, asks for the tests to be
    found and run when the harness cannot run them, and says what the copy's
    wall keeps as it is, when it keeps anything. Each paragraph is one line,
    as the model reads it and no person.
    """
    return _text(handle, rules, (_CHAT_ASK,))


def job_coding_text(handle: WorkspaceHandle, rules: TestRules) -> str:
    """Give the text for a job's run in its copy: a chat's, and the job's notes."""
    return _text(handle, rules, _JOB_ASKS)


def _text(handle: WorkspaceHandle, rules: TestRules, asks: Sequence[str]) -> str:
    paragraphs = [
        f"You are working in a copy of {_copied(handle.repo)}, on the"
        f" branch {handle.branch}, started from {handle.base[:BASE_CHARS]}."
        " Your changes stay in this copy.",
        *asks,
    ]
    if not rules.command:
        paragraphs.append(_FIND_TESTS)
    protected = protected_paths(rules)
    if protected or rules.runner_files:
        open_folders = _open_folders(handle, protected)
        paragraphs.append(_protected(protected, open_folders, rules.runner_files))
    return "\n\n".join(paragraphs)


def _copied(name: str) -> str:
    folders = folders_of(name)
    if len(folders) == 1:
        return f"the repository {name}"
    named = ", ".join(f"{repo} in {folder}/" for repo, folder in folders.items())
    return f"{len(folders)} repositories, each in its own folder ({named})"


def trial_coding_text(rules: TestRules, open_folders: Sequence[str]) -> str:
    """Give the text for a bench trial's run of a coding task, under its rules.

    It is a copy's text, but the trial's container is its copy, which has
    no branch and no base commit to name. `open_folders` are the protected
    folders the folder had at the trial's start, where new files may go.
    """
    paragraphs = [
        f"You are working in a copy of the repository {rules.repo}."
        " Your changes stay in this copy.",
        *_JOB_ASKS,
    ]
    protected = protected_paths(rules)
    if protected or rules.runner_files:
        paragraphs.append(_protected(protected, open_folders, rules.runner_files))
    return "\n\n".join(paragraphs)


def _protected(
    paths: Sequence[str], open_folders: Sequence[str], runner_files: Sequence[str]
) -> str:
    sentences: list[str] = []
    if paths:
        sentences.append(
            f"These paths are protected: {', '.join(paths)}. You may read them,"
            " and you may not change, rename, remove or make any of them."
        )
    if open_folders:
        sentences.append(
            "The one exception: you may add new files in"
            f" {', '.join(open_folders)}, and run new tests yourself with the"
            " shell."
        )
    if runner_files:
        sentences.append(
            f"No file named {', '.join(runner_files)} may be made or changed"
            " anywhere, since the test runner or Python loads them on their own."
        )
    sentences.append(
        "If a protected test looks wrong, or the task cannot be done without"
        " breaking one, stop and say so in your reply. That is a good result."
    )
    return " ".join(sentences)


def _open_folders(handle: WorkspaceHandle, paths: tuple[str, ...]) -> list[str]:
    # Only a protected folder the copy's head has is kept open for new files;
    # any other protected path is frozen whole, so the text names just those.
    kept = {
        name_key(os.path.relpath(frozen.path, handle.folder))
        for frozen in handle.frozen
        if frozen.how == "kept"
    }
    return [path for path in paths if name_key(path.rstrip("/")) in kept]
