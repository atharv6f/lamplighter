"""What only a Mac does to a packed app: its compiled files, and its signature.

Apple wants libraries in `Frameworks` and everything else in `Resources`, and
Python wants a compiled module beside its text ones. So each is moved, and a
link stays at its old place.
"""

import os
import plistlib
import re
import subprocess
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

ADHOC = "-"
_TEAM = re.compile(r"\((\w{10})\)$")
_COMPILED = (".so", ".dylib")
_HELPERS = ("lamplighter-python", "lamplighter")
APP_ID = "io.github.atharv6f.lamplighter"
# Sparkle's two programs, which put a new version in the app's place.
_SPARKLE = "org.sparkle-project.Sparkle"
_INSTALLER = f"{_SPARKLE}.Autoupdate"
_PROGRESS = f"{_SPARKLE}.Updater"
# The programs that may change the app's files. macOS would let every program
# of the same team do it, and the plain Python in the app, which runs any script
# for anybody, is one.
_MAY_UPDATE = (APP_ID, _INSTALLER, _PROGRESS)


@dataclass(frozen=True)
class UpdateList:
    """Where the app reads which versions there are, and the key that signs them."""

    address: str
    public_key: str


def run(*line: str) -> str:
    """Run a program, and give what it wrote. One that fails ends the packing."""
    done = subprocess.run(line, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise SystemExit(f"{' '.join(line)}\n{done.stdout}{done.stderr}")
    return done.stdout


def move_compiled(packages: Path, library: Path, frameworks: Path) -> None:
    """Move each compiled file to `frameworks`, and leave a link in its place.

    `packages` is the folder inside Python's `library` that modules are
    imported from. A module keeps its whole dotted name there, since two
    packages may each have a `_speedups`.
    """
    for file in list(_compiled_in(library)):
        name = _flat_name(file, packages)
        place = frameworks / name
        if place.exists():
            raise SystemExit(f"Two compiled files are named {name}.")
        file.rename(place)
        file.symlink_to(os.path.relpath(place, file.parent))
        _find_by_name(place)


def _compiled_in(folder: Path) -> Iterator[Path]:
    for path in sorted(folder.rglob("*")):
        if path.suffix in _COMPILED and path.is_file() and not path.is_symlink():
            yield path


def _flat_name(file: Path, packages: Path) -> str:
    if file.suffix == ".dylib" or not file.is_relative_to(packages):
        return file.name
    return ".".join(file.relative_to(packages).parts)


def _find_by_name(library: Path) -> None:
    # A library names the ones it needs by where they lay beside it. They are
    # all in one folder now, which both programs look in.
    changes: list[str] = []
    for line in run("otool", "-L", str(library)).splitlines()[1:]:
        needed = line.split(" (")[0].strip()
        if needed.startswith("@loader_path/"):
            changes += ["-change", needed, f"@rpath/{Path(needed).name}"]
    if library.suffix == ".dylib":
        changes += ["-id", f"@rpath/{library.name}"]
    if changes:
        run("install_name_tool", *changes, str(library))


def build_programs(source: Path, python: Path, contents: Path, number: int) -> None:
    """Compile the two programs that start the packed Python into `Helpers`."""
    frameworks, helpers = contents / "Frameworks", contents / "Helpers"
    helpers.mkdir(exist_ok=True)
    parts = {
        "lamplighter": ("lamplighter.c", "trial_start.c", "packed_python.c"),
        "lamplighter-python": ("lamplighter_python.c", "packed_python.c"),
    }
    for name, files in parts.items():
        run(
            *("xcrun", "clang", "-O2", "-Wall", "-Wextra", "-Werror"),
            *("-arch", "arm64", "-mmacosx-version-min=26.0"),
            f"-DBUILD_NUMBER={number}",
            *("-isystem", str(python / "include" / "python3.13")),
            *(str(source / file) for file in files),
            *(f"-L{frameworks}", "-lpython3.13"),
            "-Wl,-rpath,@executable_path/../Frameworks",
            *("-o", str(helpers / name)),
        )


def team_of(identity: str) -> str | None:
    """Give the team in a Developer ID's name, or None for any other identity.

    Only Apple gives teams. A certificate made on one Mac has none.
    """
    found = _TEAM.search(identity)
    return found[1] if found else None


def finish_info(
    contents: Path, shown: str, number: int, identity: str, updates: UpdateList | None
) -> None:
    """Write what the app is into its `Info.plist`.

    That is its name and version, who may change it and, when it has a list of versions,
    where that is. With no list the app never looks for a new one.
    """
    path = contents / "Info.plist"
    info = plistlib.loads(path.read_bytes())
    info["CFBundleIdentifier"] = APP_ID
    info["CFBundleName"] = "Lamplighter"
    info["CFBundleShortVersionString"] = shown
    info["CFBundleVersion"] = str(number)
    # An installed app has no clone: its own command is inside it.
    info.pop("LamplighterCheckout", None)
    team = team_of(identity)
    if team is not None:
        info["NSUpdateSecurityPolicy"] = {"AllowProcesses": {team: list(_MAY_UPDATE)}}
    if updates is not None:
        info |= _update_keys(updates)
    path.write_bytes(plistlib.dumps(info))


def _update_keys(updates: UpdateList) -> dict[str, object]:
    return {
        "SUFeedURL": updates.address,
        "SUPublicEDKey": updates.public_key,
        # The list is signed too, so nobody who can change it can hold a
        # version back or name another app's. Nothing is unpacked unchecked.
        "SURequireSignedFeed": True,
        "SURequireFeedBundleIdentifier": True,
        "SUVerifyUpdateBeforeExtraction": True,
        "SUAllowsPackageUpdates": False,
        # The app says when to look, and puts a version in itself.
        "SUEnableAutomaticChecks": False,
        "SUAllowsAutomaticUpdates": False,
    }


def sign(app: Path, identity: str) -> None:
    """Sign everything compiled in the app, from the inside out, and the app last.

    The small apps inside keep the one right each of them needs. Nothing else
    has any.
    """
    contents = app / "Contents"
    for library in sorted((contents / "Frameworks").iterdir()):
        if library.name == "Sparkle.framework":
            _sign_sparkle(library / "Versions" / "B", identity)
        _sign(library, identity)
    for name in _HELPERS:
        # A name of its own for the plain Python, so nothing macOS grants the
        # app is granted to a script.
        _sign(contents / "Helpers" / name, identity, "-i", f"{APP_ID}.{_part(name)}")
    for inner in sorted((contents / "Helpers").glob("*.app")):
        _sign(inner, identity, "--preserve-metadata=entitlements,identifier")
    _sign(app, identity)
    run("codesign", "--verify", "--deep", "--strict", str(app))


def _sign_sparkle(version: Path, identity: str) -> None:
    for service in sorted((version / "XPCServices").glob("*.xpc")):
        _sign(service, identity, "--preserve-metadata=entitlements,identifier")
    _sign(version / "Autoupdate", identity, "-i", _INSTALLER)
    _sign(version / "Updater.app", identity, "-i", _PROGRESS)


def _part(helper: str) -> str:
    return "python" if helper == "lamplighter-python" else "service"


def _sign(code: Path, identity: str, *more: str) -> None:
    # The hardened runtime loads only libraries of the program's own team, and a
    # signature with no team would load none. Apple's server gives the time, which
    # Apple's check asks for.
    words: Sequence[str] = ("--timestamp", "--options", "runtime")
    if team_of(identity) is None:
        words = ("--timestamp=none",)
    run("codesign", "--force", *words, *more, "--sign", identity, str(code))
