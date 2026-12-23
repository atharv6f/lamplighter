"""Reads `[code]` and its repositories: where coding runs, and what it may copy.

These are place settings, like the work folder: they say where things
are on this Mac and are not part of a config's record. What they change
in a run reaches the run's spec, and so its config id, when a coding
session starts.
"""

import dataclasses
import math
import os
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import urlsplit

from lamplighter.core import in_protected
from lamplighter.ports import (
    TestRules,
    from_plain,
    is_branch_name,
    is_github_name,
)

# The folders a sync tool may copy, which would copy the copies too. The
# last holds Dropbox's, Google Drive's and OneDrive's folders.
_SYNCED = (
    "Documents",
    "Desktop",
    "Downloads",
    "Library/Mobile Documents",
    "Library/CloudStorage",
)
_REPO_NAME = re.compile(r"[a-z][a-z0-9-]{0,39}")
# `lamplighter code <word>` reads these as its own commands, not repositories.
_COMMAND_WORDS = ("list", "diff", "discard")
_AUTHOR = re.compile(r"[^<>]*\S[^<>]* <[^<>\s]+@[^<>\s]+>")
# Control and format characters, and the two Unicode line breaks.
_UNSEEN = ("Cc", "Cf", "Co", "Cs", "Cn", "Zl", "Zp")
# Every file pytest 9 reads its settings from at the root, and uv's and
# the build's, so no change of the agent can change how the tests run.
_PROTECTED = (
    "tests",
    "pyproject.toml",
    "uv.lock",
    "uv.toml",
    ".python-version",
    "setup.py",
    "setup.cfg",
    "pytest.ini",
    ".pytest.ini",
    "pytest.toml",
    ".pytest.toml",
    "tox.ini",
    "Makefile",
)
# What the `[code]` table takes when it leaves a key out.
CODE_DEFAULTS: Mapping[str, Any] = {
    "dir": "~/lamplighter-code",
    "git": "/opt/homebrew/bin/git",
    "uv": "/opt/homebrew/bin/uv",
    "author": "Lamplighter <lamplighter@localhost.invalid>",
    "max_lines": 1000,
    "max_files": 50,
    "max_steps": 80,
    "max_seconds": 3600,
    "max_tokens": 10_000_000,
    "max_dollars": 3.0,
    "repos": [],
}
# The files the test runner or Python loads on their own, by default.
RUNNER_FILES = ("conftest.py", "sitecustomize.py", "usercustomize.py")
# What a repository entry takes when it leaves a key out.
REPO_DEFAULTS: Mapping[str, Any] = {
    "default_branch": "main",
    "remote": None,
    "github": None,
    "protected": list(_PROTECTED),
    "runner_files": list(RUNNER_FILES),
    "test_seconds": 900,
    "env": "none",
    "loopback": False,
    "record": [],
}
_REPO_REQUIRED = ("name", "path", "test_command")


@dataclass(frozen=True, slots=True)
class CodeRepo:
    """One repository a coding session may copy, and how its tests run.

    `path` is the real folder that holds its `.git`, or None for one that
    is only on GitHub. `default_branch` is None for the one GitHub says it
    has. With no `test_command` the harness runs no tests of its own, and
    the agent finds how the repository runs them. `protected` paths
    and `runner_files` names may be read in a copy, never changed.
    `record` names the folders whose Python files the recorder watches.
    """

    name: str
    path: str | None
    default_branch: str | None
    remote: str | None
    github: str | None
    protected: tuple[str, ...]
    runner_files: tuple[str, ...]
    test_command: tuple[str, ...]
    test_seconds: int
    env: Literal["uv", "none"]
    loopback: bool
    record: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CodeSettings:
    """The `[code]` table: the copies' folder, the programs, a coding run's limits.

    `dir` is the real folder under your home folder that holds the
    copies, the stages and their caches. `git` and `uv` are the programs
    the harness runs; `uv` is checked only when a repository asks for it.
    The run limits take the place of `[run]`'s in a coding run. The file
    gives the dollars as `max_dollars`, a number above 0.
    """

    dir: str
    git: str
    uv: str
    author: str
    max_lines: int
    max_files: int
    max_steps: int
    max_seconds: int
    max_tokens: int
    max_micro_dollars: int
    repos: tuple[CodeRepo, ...]


def repo_on_github(name: str) -> CodeRepo:
    """Give the repository `owner/name` on GitHub, which no settings name.

    Nothing about it was ever asked of you, so nothing is claimed: which
    files its tests need left alone is not known, and none is protected.
    """
    return CodeRepo(
        name=name,
        path=None,
        default_branch=None,
        remote=f"https://github.com/{name}.git",
        github=name,
        protected=(),
        runner_files=(),
        test_command=(),
        test_seconds=REPO_DEFAULTS["test_seconds"],
        env="none",
        loopback=False,
        record=(),
    )


def joined_on_github(name: str) -> CodeRepo:
    """Give the entry of a joined name: several repositories on GitHub as one.

    There is no one place on GitHub to push it to or to review it from.
    """
    return dataclasses.replace(repo_on_github(name), remote=None, github=None)


def read_code(
    table: object,
    home: Path,
    taken: Mapping[str, str],
    protected: Mapping[str, str],
) -> CodeSettings | None:
    """Read the `[code]` table, or give None when the settings have none.

    `taken` names the folders, by their setting, that the copies' folder
    and each repository must stay apart from: the store, the tool folders
    and the checks' scratch folder. `protected` names the folders no run
    may change, such as the settings file's and the checkout, which the
    copies' folder must stay apart from too: a copy inside one could not be
    changed at all. A repository may be one of them, since only a copy is
    ever written. Raises ValueError for a key the table
    does not know, a value of the wrong type or out of its range, or a
    folder or program that breaks a rule.
    """
    if table is None:
        return None
    code = _filled("code", table, CODE_DEFAULTS, ())
    listed = _listed(code.pop("repos"))
    code["max_micro_dollars"] = _micro_dollars(code.pop("max_dollars"))
    settings = _from("code", CodeSettings, {**code, "repos": []})
    _check_limits(settings)
    folder = _code_dir(settings.dir, home, {**taken, **protected})
    repos = tuple(
        _checked_repo(_from(f"code.repos[{n}]", CodeRepo, _repo(n, repo)), home)
        for n, repo in enumerate(listed)
    )
    _check_repos(repos, folder, taken)
    _check_programs(settings, repos)
    return dataclasses.replace(settings, dir=str(folder), repos=repos)


def rules_of_repo(repo: CodeRepo, settings: CodeSettings) -> TestRules:
    """Give how a repository's tests are run, from its entry and `[code]`'s caps.

    The caps are yours to set beside a repository's entry. One on GitHub has
    no entry, so they would refuse its push for a limit you never saw.
    """
    capped = repo.path is not None
    return TestRules(
        repo=repo.name,
        command=repo.test_command,
        seconds=repo.test_seconds,
        protected=repo.protected,
        runner_files=repo.runner_files,
        modules=modules_run_by(repo.test_command),
        env=repo.env,
        loopback=repo.loopback,
        record=repo.record,
        max_lines=settings.max_lines if capped else None,
        max_files=settings.max_files if capped else None,
    )


def modules_run_by(command: tuple[str, ...]) -> tuple[str, ...]:
    """Give the top-level names of the modules the command runs with `-m`."""
    # Python looks in the current folder first for the module `-m` names,
    # so a top-level file or folder of that name would run in its place.
    # A `-m` meant for another program, such as pytest's marks, protects a
    # name for nothing, which costs nothing.
    found: list[str] = []
    for place, part in enumerate(command):
        if part == "-m" and place + 1 < len(command):
            found.append(command[place + 1])
        elif part.startswith("-m") and len(part) > 2:
            found.append(part[2:])
    return tuple(dict.fromkeys(name.split(".")[0] for name in found if name))


def _filled(
    where: str, table: object, defaults: Mapping[str, Any], required: tuple[str, ...]
) -> dict[str, Any]:
    if not isinstance(table, dict):
        raise ValueError(f"{where} must be a table")
    given = cast(dict[str, Any], table)
    unknown = sorted(set(given) - set(defaults) - set(required))
    if unknown:
        raise ValueError(f"{where} has a key it does not know: {unknown[0]}")
    missing = [key for key in required if key not in given]
    if missing:
        raise ValueError(f"{where} needs {missing[0]}")
    return {**defaults, **given}


def _repo(n: int, table: object) -> dict[str, Any]:
    return _filled(f"code.repos[{n}]", table, REPO_DEFAULTS, _REPO_REQUIRED)


def _from[T](where: str, record: type[T], plain: dict[str, Any]) -> T:
    try:
        return from_plain(record, plain)
    except ValueError as error:
        raise ValueError(f"{where}: {error}") from None


def _micro_dollars(value: object) -> int:
    # As a job's limit is read: a whole number or a finite one with a
    # point, rounded down to micro-dollars, and at least one of those.
    number = type(value) in (int, float) and math.isfinite(cast(float, value))
    micro = int(cast(float, value) * 1_000_000) if number else 0
    if micro < 1:
        raise ValueError("code.max_dollars must be a number above 0")
    return micro


def _listed(value: object) -> list[object]:
    if not isinstance(value, list):
        raise ValueError("code.repos must be a list of tables")
    return cast(list[object], value)


def _check_limits(settings: CodeSettings) -> None:
    ranges = {
        "max_lines": (settings.max_lines, 100_000),
        "max_files": (settings.max_files, 10_000),
    }
    for name, (value, most) in ranges.items():
        if not 1 <= value <= most:
            raise ValueError(f"code.{name} must be from 1 to {most:,}, not {value}")
    for name in ("max_steps", "max_seconds", "max_tokens"):
        if getattr(settings, name) < 1:
            raise ValueError(f"code.{name} must be at least 1")
    if not _is_author(settings.author):
        raise ValueError("code.author must be 'Name <address>', 3 to 200 characters")


def _is_author(author: str) -> bool:
    shown = not any(unicodedata.category(c) in _UNSEEN for c in author)
    return shown and len(author) <= 200 and _AUTHOR.fullmatch(author) is not None


def _code_dir(setting: str, home: Path, taken: Mapping[str, str]) -> Path:
    folder = _real("code.dir", setting, home)
    # The walls' read rule closes the home folder, so no wall reads a copy
    # of another, a stage or a cache by its path.
    real_home = home.resolve()
    if _within(real_home, folder) or not _within(folder, real_home):
        raise ValueError("code.dir must be a folder under your home folder")
    _check_not_synced("code.dir", folder, home)
    for name, place in taken.items():
        real = Path(place).resolve()
        if _within(folder, real) or _within(real, folder):
            raise ValueError(f"code.dir must not be {name}, hold it or be inside it")
    return folder


def _checked_repo(repo: CodeRepo, home: Path) -> CodeRepo:
    where = f"code.repos {repo.name!r}"
    if _REPO_NAME.fullmatch(repo.name) is None:
        raise ValueError(
            f"{where}: a name is 1 to 40 of a-z, 0-9 and -, with a letter first"
        )
    if repo.name in _COMMAND_WORDS:
        raise ValueError(f"{where}: lamplighter code takes that name as a command")
    assert repo.path is not None and repo.default_branch is not None, (
        "the settings name both, or their defaults do"
    )
    path = _real(f"{where} path", repo.path, home)
    if not (path / ".git").exists():
        raise ValueError(f"{where}: {path} holds no .git")
    _check_not_synced(f"{where} path", path, home)
    if not is_branch_name(repo.default_branch):
        raise ValueError(f"{where}: {repo.default_branch!r} is not a branch name")
    if repo.remote is not None and not is_remote(repo.remote):
        raise ValueError(f"{where}: remote must be https:// with no user and no port")
    if repo.github is not None and not is_github_name(repo.github):
        raise ValueError(f"{where}: github must be owner/name")
    _check_paths(where, "protected", repo.protected, 100)
    _check_paths(where, "record", repo.record, 20)
    _check_runner_files(where, repo.runner_files)
    _check_tests(where, repo)
    return dataclasses.replace(repo, path=str(path))


def is_remote(url: str) -> bool:
    """Say whether `url` is a remote a push may go to: https, with no user or port."""
    # `urlsplit` drops a tab or a line break before it reads the address,
    # so they are refused first, or the setting would keep them.
    if any(c.isspace() or unicodedata.category(c) in _UNSEEN for c in url):
        return False
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        return False
    named = parts.hostname is not None and "@" not in parts.netloc
    return parts.scheme == "https" and named and port is None


def _check_paths(where: str, key: str, paths: tuple[str, ...], most: int) -> None:
    if len(paths) > most:
        raise ValueError(f"{where}: {key} holds at most {most} paths")
    for path in paths:
        # A folder may be written with a slash at its end.
        parts = path.removesuffix("/").split("/")
        # Folded, as the Mac's disk compares a name.
        if path.startswith("/") or any(
            part in ("", ".", "..") or part.casefold() == ".git" for part in parts
        ):
            raise ValueError(
                f"{where}: {key} holds {path!r}, not a plain relative path"
            )


def _check_runner_files(where: str, names: tuple[str, ...]) -> None:
    if len(names) > 20:
        raise ValueError(f"{where}: runner_files holds at most 20 names")
    for name in names:
        if not name or "/" in name or name in (".", ".."):
            raise ValueError(f"{where}: runner_files holds {name!r}, not a file name")


def _check_tests(where: str, repo: CodeRepo) -> None:
    if not 1 <= len(repo.test_command) <= 32 or not repo.test_command[0]:
        raise ValueError(f"{where}: test_command is 1 to 32 words, the first not empty")
    if not 30 <= repo.test_seconds <= 3_600:
        raise ValueError(f"{where}: test_seconds must be from 30 to 3,600")


def _check_repos(
    repos: tuple[CodeRepo, ...], folder: Path, taken: Mapping[str, str]
) -> None:
    names = [repo.name for repo in repos]
    for name in names:
        if names.count(name) > 1:
            raise ValueError(f"code.repos: {name!r} is named twice")
    folders = {repo.name: Path(repo.path) for repo in repos if repo.path is not None}
    for repo, path in folders.items():
        # A run may write in each of these, and a source must not change.
        for name, place in taken.items():
            if _within(path, Path(place).resolve()):
                raise ValueError(f"code.repos {repo!r} is inside {name}")
        if _within(path, folder) or _within(folder, path):
            raise ValueError(f"code.repos {repo!r}: code.dir and it overlap")
        for other, place in folders.items():
            if other != repo and _within(path, place):
                raise ValueError(f"code.repos {repo!r} is inside {other!r}")


def _check_programs(settings: CodeSettings, repos: tuple[CodeRepo, ...]) -> None:
    # Whether git is there, and is one that will do, is asked as the service
    # starts: a Mac without it still chats, and only coding says why not.
    if not Path(settings.git).is_absolute():
        raise ValueError(f"code.git must be an absolute path, not {settings.git!r}")
    if any(repo.env == "uv" for repo in repos):
        _check_program("code.uv", settings.uv)


def _check_program(name: str, path: str) -> None:
    runs = os.path.isfile(path) and os.access(path, os.X_OK)
    if not Path(path).is_absolute() or not runs:
        raise ValueError(f"{name} must be the absolute path of a program, not {path!r}")


def _within(inner: Path, outer: Path) -> bool:
    # Part by part, folded and in NFD, as the Mac's disk compares names.
    return in_protected(str(inner), "/", (str(outer),))


def _check_not_synced(name: str, folder: Path, home: Path) -> None:
    for synced in _SYNCED:
        if _within(folder, (home / synced).resolve()):
            raise ValueError(f"{name} is inside ~/{synced}, which a sync tool may copy")


def _real(name: str, setting: str, home: Path) -> Path:
    if setting == "~" or setting.startswith("~/"):
        return (home / setting[2:]).resolve()
    if Path(setting).is_absolute():
        return Path(setting).resolve()
    raise ValueError(f"{name} must start with ~/ or /, not {setting!r}")
