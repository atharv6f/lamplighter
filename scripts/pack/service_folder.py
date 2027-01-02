"""Lays out the service inside the app: Python's library, the packages and our code.

Nothing here is the Mac's own, so the tests lay out a service on Linux too, and
run it. What only a Mac can do, moving the compiled files and signing them, is
in `mac_files.py`.
"""

import json
import shutil
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from lamplighter.adapters import toml_text

LIBRARY = Path("python") / "lib" / "python3.13"
PACKAGES = LIBRARY / "site-packages"
# Windows, teaching and test parts of Python, and what installs packages. The
# packages folder comes from us.
_LEFT_OUT_OF_PYTHON = (
    "_pyrepl",
    "ensurepip",
    "idlelib",
    "pydoc_data",
    # Homebrew's Python adds a folder outside the app with it at every start.
    "sitecustomize.py",
    "site-packages",
    "test",
    "tkinter",
    "turtle.py",
    "turtledemo",
    "venv",
)
# They open windows with Tk, which is left out.
_NEEDS_TK = ("_tkinter.*", "_imagingtk.*")
# The files of the repository the service reads, kept at the same places.
_READ_AS_THEY_ARE = (
    Path("bench") / "bench.toml",
    Path("bench") / "rollout_rule.toml",
    Path("bench") / "memory" / "probes.toml",
    Path("bench") / "memory" / "seed",
)
SETTINGS = Path("lamplighter.toml")
_LICENCE_NAMES = ("LICEN[CS]E*", "COPYING*", "NOTICE*", "AUTHORS*")


@dataclass(frozen=True, slots=True)
class Version:
    """A version of the app: what people see, its whole number, and its commit."""

    shown: str
    number: int
    commit: str


@dataclass(frozen=True, slots=True)
class Sources:
    """What goes into the service: a Python, the packages installed for it, and us."""

    python: Path
    packages: Path
    repository: Path


def lay_out(service: Path, sources: Sources, version: Version) -> None:
    """Fill the folder `service`, which must not be there yet."""
    library = sources.python / "lib" / "python3.13"
    shutil.copytree(library, service / LIBRARY, symlinks=True, ignore=_python_parts)
    packages = service / PACKAGES
    shutil.copytree(sources.packages, packages, ignore=_package_parts)
    code = sources.repository / "src" / "lamplighter"
    shutil.copytree(code, packages / "lamplighter", ignore=_caches)
    for folder in (service / LIBRARY, packages):
        for name in _NEEDS_TK:
            for found in folder.rglob(name):
                found.unlink()
    files = service / "files"
    for name in _READ_AS_THEY_ARE:
        _copy(sources.repository / name, files / name)
    ours = (sources.repository / SETTINGS).read_text(encoding="utf-8")
    (files / SETTINGS).write_text(packed_settings(ours), encoding="utf-8")
    note = {"version": version.shown, "number": version.number}
    text = json.dumps({**note, "commit": version.commit}, indent=2)
    (service / "build.json").write_text(text + "\n", encoding="utf-8")


def _copy(source: Path, place: Path) -> None:
    place.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, place)
    else:
        shutil.copyfile(source, place)


def packed_settings(text: str) -> str:
    """Give the settings of an installed app from the repository's own.

    A model that a script of the repository starts isn't there, and one you
    choose in set-up is run by the service itself. So every model with a server
    of its own goes, and its name from the routes.
    """
    plain = tomllib.loads(text)
    models = cast(list[dict[str, Any]], plain["models"])
    plain["models"] = [model for model in models if "server" not in model]
    left = {model["name"] for model in plain["models"]}
    routes = cast(list[dict[str, Any]], plain["routes"])
    for route in routes:
        route["models"] = [name for name in route["models"] if name in left]
    plain["routes"] = [route for route in routes if route["models"]]
    return "# Lamplighter's own settings. Yours are laid over them.\n\n" + toml_text(
        plain
    )


def put_licences(packages: Path, python: Path, into: Path) -> None:
    """Copy the licence of Python and of every package to `into`.

    Raises ValueError for a package that brings none, so that one is looked up
    before the app is given to anybody.
    """
    into.mkdir(parents=True)
    shutil.copyfile(python / "lib/python3.13/LICENSE.txt", into / "Python.txt")
    for info in sorted(packages.glob("*.dist-info")):
        name = info.name.removesuffix(".dist-info")
        texts = _licences(info)
        if not texts:
            raise ValueError(f"{name} brings no licence")
        for text in texts:
            place = into / name / text.relative_to(info)
            place.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(text, place)


def _licences(info: Path) -> Sequence[Path]:
    # A folder of them, under any file names, or texts beside the package's facts.
    named = [found for name in _LICENCE_NAMES for found in info.glob(name)]
    found = {*named, *(info / "licenses").rglob("*")}
    return sorted(path for path in found if path.is_file())


def _python_parts(folder: str, names: Sequence[str]) -> set[str]:
    left = {name for name in names if name.startswith("config-3.13")}
    if Path(folder).name == "python3.13":
        left |= {name for name in names if name in _LEFT_OUT_OF_PYTHON}
    return left | _caches(folder, names)


def _package_parts(folder: str, names: Sequence[str]) -> set[str]:
    # `bin` at the top holds commands that name the Python they were made for.
    left = {name for name in names if name in ("tests", "bin", ".lock")}
    return left | _caches(folder, names)


def _caches(folder: str, names: Sequence[str]) -> set[str]:
    del folder
    return {name for name in names if name in ("__pycache__", ".DS_Store")}
