"""Says where the running code is: in a clone of the repository, or in the app.

An installed app carries the code, Python and the packages, so there is no
clone beside it, no git and nothing to build. Every file of Lamplighter's own
is found through `CODE`, so no other code needs to know which of the two it is.
"""

import importlib.metadata
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.app.code_revision import REPO_ROOT, code_revision
from lamplighter.app.protected import checked_checkout

# The note the packing leaves in the app, which names the version and commit.
BUILD_NOTE = "build.json"
# The files of a clone that the service reads, in the app at the same places.
FILES = "files"
# How many folders this file lies under the app's `service` folder, which is
# laid out as service/python/lib/python3.13/site-packages/lamplighter/app.
_UNDER_SERVICE = 6
# The service's folder is Lamplighter.app/Contents/Resources/service.
_UNDER_APP = 2
# Your own settings of an installed app, which only holds what you changed.
YOUR_SETTINGS = Path("~/.config/lamplighter-handtest/settings.toml")
# What the installed app keeps about its own versions: which one works, and a
# copy of the store while a new one shows that it does.
VERSIONS_FOLDER = Path("~/Library/Application Support/Lamplighter-handtest")


@dataclass(frozen=True, slots=True)
class Build:
    """What an installed app says of itself: its version, its number and its commit.

    `number` goes up by one with each version, so two can be told apart as
    newer and older.
    """

    version: str
    number: int
    commit: str


@dataclass(frozen=True, slots=True)
class CodePlace:
    """Where the code and the files it reads are.

    `root` is what no agent may change: the clone, or the whole app. `files`
    holds Lamplighter's own files as a clone lays them out. `build` is None in
    a clone.
    """

    root: Path
    files: Path
    build: Build | None

    @property
    def our_settings(self) -> Path:
        """The settings file that comes with the code."""
        return self.files / "lamplighter.toml"

    @property
    def version(self) -> str:
        """The version that the servers and sites Lamplighter asks are told."""
        if self.build is None:
            return importlib.metadata.version("lamplighter")
        # Our code is laid in the app as plain files, so it has no record there
        # of being installed.
        return self.build.version

    def front_program(self) -> Path | None:
        """Give the app's own `lamplighter` program, or None in a clone."""
        if self.build is None:
            return None
        return self.root / "Contents" / "Helpers" / "lamplighter"

    def settings_to_read(self) -> Path:
        """Give the settings file a command reads when it is told of no other.

        From a clone it is the one in the folder the command runs in.
        """
        if self.build is None:
            return Path(self.our_settings.name)
        return Path(os.path.expanduser(YOUR_SETTINGS))

    def revision(self) -> str:
        """Name the code that runs: its commit, with a mark when it was changed."""
        if self.build is None:
            return code_revision(self.root)
        # The app's signature holds its files, so it is always as it was built.
        return self.build.commit

    def protected_root(self) -> Path:
        """Give `root`, resolved. Raises ValueError for a clone that isn't ours."""
        if self.build is None:
            return checked_checkout(self.root)
        return self.root.resolve()


def code_place(code: Path) -> CodePlace:
    """Give the place of the code whose `code_place.py` is the file `code`.

    Raises ValueError for an app whose build note doesn't read: its files were
    changed, and nothing in it can be trusted to be ours.
    """
    parents = code.resolve().parents
    service = parents[_UNDER_SERVICE] if len(parents) > _UNDER_SERVICE else None
    if service is None or not (service / BUILD_NOTE).is_file():
        return CodePlace(root=REPO_ROOT, files=REPO_ROOT, build=None)
    return CodePlace(
        root=service.parents[_UNDER_APP],
        files=service / FILES,
        build=_read_note(service / BUILD_NOTE),
    )


def _read_note(note: Path) -> Build:
    try:
        plain = cast(dict[str, object], json.loads(note.read_bytes()))
        version, number, commit = plain["version"], plain["number"], plain["commit"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError(f"{note} does not read: {error}") from error
    if not isinstance(number, int) or not isinstance(version, str):
        raise ValueError(f"{note} names no version")
    if not isinstance(commit, str):
        raise ValueError(f"{note} names no commit")
    return Build(version, number, commit)


# Worked out once: the code that runs does not move while it runs.
CODE = code_place(Path(__file__))
