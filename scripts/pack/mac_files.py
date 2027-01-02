"""What only a Mac does to a packed app: its compiled files, and its signature.

Apple wants libraries in `Frameworks` and everything else in `Resources`, and
Python wants a compiled module beside its text ones. So each is moved, and a
link stays at its old place.
"""

import os
import plistlib
import subprocess
from collections.abc import Iterator, Sequence
from pathlib import Path

ADHOC = "-"
_COMPILED = (".so", ".dylib")
_HELPERS = ("lamplighter-python", "lamplighter")
APP_ID = "io.github.atharv6f.lamplighter"
# The programs that may change the app's files: the app alone, and the updater
# inside it, which runs under the app's own name.
_MAY_UPDATE = (APP_ID,)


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
    """Give the team in a Developer ID's name, or None when signing for this Mac."""
    if identity == ADHOC:
        return None
    _, _, last = identity.rpartition("(")
    return last.rstrip(")")


def finish_info(contents: Path, shown: str, number: int, identity: str) -> None:
    """Write the version into the app's `Info.plist`, and who may change the app."""
    path = contents / "Info.plist"
    info = plistlib.loads(path.read_bytes())
    info["CFBundleShortVersionString"] = shown
    info["CFBundleVersion"] = str(number)
    # An installed app has no clone: its own command is inside it.
    info.pop("LamplighterCheckout", None)
    team = team_of(identity)
    if team is not None:
        info["NSUpdateSecurityPolicy"] = {"AllowProcesses": {team: list(_MAY_UPDATE)}}
    path.write_bytes(plistlib.dumps(info))


def sign(app: Path, identity: str) -> None:
    """Sign everything compiled in the app, from the inside out, and the app last.

    The small apps inside keep the one right each of them needs. Nothing else
    has any.
    """
    contents = app / "Contents"
    for library in sorted((contents / "Frameworks").iterdir()):
        _sign(library, identity)
    for name in _HELPERS:
        # A name of its own for the plain Python, so nothing macOS grants the
        # app is granted to a script.
        _sign(contents / "Helpers" / name, identity, "-i", f"{APP_ID}.{_part(name)}")
    for inner in sorted((contents / "Helpers").glob("*.app")):
        _sign(inner, identity, "--preserve-metadata=entitlements,identifier")
    _sign(app, identity)
    run("codesign", "--verify", "--deep", "--strict", str(app))


def _part(helper: str) -> str:
    return "python" if helper == "lamplighter-python" else "service"


def _sign(code: Path, identity: str, *more: str) -> None:
    # The hardened runtime loads only libraries of the program's own team, and a
    # signature for this Mac alone names none. Apple's server gives the time,
    # which Apple's check asks for.
    words: Sequence[str] = ("--timestamp", "--options", "runtime")
    if identity == ADHOC:
        words = ("--timestamp=none",)
    run("codesign", "--force", *words, *more, "--sign", identity, str(code))
