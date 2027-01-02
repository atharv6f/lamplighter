"""Reads and writes your settings, whether they are one file or laid over ours.

From a clone the settings are one file. An installed app lays your file over
the one it carries, so a path alone doesn't say what counts. Everything that
reads or changes the settings does it here, as the text of one whole file, and
only this file knows that there may be two.
"""

import contextlib
import os
import tomllib
from pathlib import Path
from typing import Any

from lamplighter.adapters import replace_flushed, toml_text
from lamplighter.app.code_place import CODE, YOUR_SETTINGS
from lamplighter.app.settings_layers import changes_from, laid_over

_LEAD = (
    "# What you changed in Lamplighter's settings. The rest come with the app.\n"
    "# Lamplighter writes this file, and keeps no comment in it.\n\n"
)


def read_settings(path: Path) -> dict[str, Any]:
    """Give the settings that count for the file at `path`, as plain values.

    Raises OSError when the file doesn't open, and ValueError when it isn't
    TOML. Your file over ours may be missing: you changed nothing then.
    """
    ours = _ours_under(path)
    if ours is None:
        with path.open("rb") as file:
            return tomllib.load(file)
    return laid_over(_loaded(ours), _yours(path))


def settings_text(path: Path) -> str:
    """Give the settings that count as the text of one file, to change a part of.

    A file that isn't TOML is given as it is, since whoever changes a part of it
    says in their own words why they can't. Raises OSError when it doesn't open.
    """
    if _ours_under(path) is not None:
        with contextlib.suppress(ValueError):
            return toml_text(read_settings(path))
    return path.read_text(encoding="utf-8")


def replace_settings(path: Path, text: str) -> None:
    """Make `text` the settings, and keep only what differs from ours.

    The file is replaced whole, so a kill leaves the old one or the new one.
    Raises OSError when the drive refuses, and ValueError for a text that isn't
    TOML, before anything is written.
    """
    replace_flushed(path, _kept_text(path, text).encode("utf-8"))


def _kept_text(path: Path, text: str) -> str:
    ours = _ours_under(path)
    if ours is None:
        return text
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    return _LEAD + toml_text(changes_from(_loaded(ours), tomllib.loads(text)))


def _ours_under(path: Path) -> Path | None:
    # Only your own file lies over ours. A file you name yourself, such as a
    # trial's, is whole.
    if CODE.build is None:
        return None
    yours = Path(os.path.expanduser(YOUR_SETTINGS))
    return CODE.our_settings if path == yours else None


def _yours(path: Path) -> dict[str, Any]:
    return _loaded(path) if path.exists() else {}


def _loaded(path: Path) -> dict[str, Any]:
    with path.open("rb") as file:
        return tomllib.load(file)
