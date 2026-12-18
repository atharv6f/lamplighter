"""Which changed paths can run code once checked out, or change how a diff shows.

Pure. A reviewer reads a change in a diff, so a path that runs on its own
once the branch is checked out, or that changes what GitHub shows of the
change, needs a look of its own. Names are compared as a Mac's disk
compares them, so a case or a form of a letter cannot slip past.
"""

from collections.abc import Sequence

from lamplighter.ports import is_loadable, is_runner_name, name_key

# Folders whose files a tool or an editor runs on its own, wherever they are.
_RUNNING_FOLDERS = (".github", ".vscode", ".idea", ".devcontainer")
# Names whose files a tool runs on its own, or that fetch code to run.
_RUNNING_NAMES = (
    ".gitmodules",
    ".pre-commit-config.yaml",
    ".envrc",
    "makefile",
    "setup.py",
    "noxfile.py",
    "pyproject.toml",
)
# Names whose files change how GitHub shows the change, such as one that
# folds a file away as made by a program.
_SHOWING_NAMES = (".gitattributes",)


def can_run_code(path: str, runner_files: Sequence[str]) -> bool:
    """Say whether the path can run code where the branch is checked out.

    `runner_files` names the files the repository's test runner or Python
    loads on their own.
    """
    *folders, name = path.split("/")
    return (
        any(name_key(folder) in _RUNNING_FOLDERS for folder in folders)
        or name_key(name) in _RUNNING_NAMES
        or is_runner_name(name, runner_files)
        or is_loadable(path)
    )


def changes_how_shown(path: str) -> bool:
    """Say whether the path changes how GitHub shows the change."""
    return name_key(path.split("/")[-1]) in _SHOWING_NAMES
