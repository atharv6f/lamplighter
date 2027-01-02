"""Makes the app that people install: `uv run python -m scripts.pack`.

It takes the app Xcode built, puts the service in it, and signs it:

    make mac-app
    uv run python -m scripts.pack --version 0.9 --number 9 --sign "-"

`--sign` is the name or the fingerprint of the Developer ID to sign with. `-`, or
a certificate made on this Mac, signs without the hardened runtime's check of who
made each library, so such an app is for a try of everything but that.

`--updates` and `--key` name the signed list of versions the app reads and the
public half of the key that signs them. Without them the app never looks for a
new version.
"""

import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path

from scripts.pack import mac_files
from scripts.pack.python_source import VERSION, fetched_python
from scripts.pack.service_agent import put_agent
from scripts.pack.service_folder import (
    LIBRARY,
    PACKAGES,
    Sources,
    Version,
    lay_out,
    put_licences,
)
from scripts.pack.signer import ADHOC, find_signer

REPOSITORY = Path(__file__).resolve().parents[2]
BUILT = REPOSITORY / "mac" / "build" / "Lamplighter.app"
INTO = REPOSITORY / "mac" / "build" / "installed"
CACHE = Path.home() / "Library" / "Caches" / "Lamplighter-pack"


def main() -> None:
    """Pack and sign the app, and say where it is."""
    parser = argparse.ArgumentParser(prog="scripts.pack")
    parser.add_argument("--version", required=True, help="what people see: 1.5")
    parser.add_argument("--number", required=True, type=int, help="one up each time")
    parser.add_argument("--sign", default=ADHOC, metavar="IDENTITY")
    parser.add_argument("--updates", metavar="ADDRESS")
    parser.add_argument("--key", metavar="PUBLIC_KEY")
    args = parser.parse_args()
    if (args.updates is None) != (args.key is None):
        parser.error("--updates and --key go together")
    updates = args.updates and mac_files.UpdateList(args.updates, args.key)
    signer = find_signer(args.sign, mac_files.run)
    version = Version(args.version, args.number, _commit())
    app = INTO / "Lamplighter.app"
    shutil.rmtree(app, ignore_errors=True)
    shutil.copytree(BUILT, app, symlinks=True)
    with tempfile.TemporaryDirectory() as made:
        python = fetched_python(CACHE, Path(made))
        packages = Path(made) / "packages"
        install_packages(REPOSITORY, packages)
        _fill(app / "Contents", Sources(python, packages, REPOSITORY), version)
    mac_files.finish_info(
        app / "Contents", args.version, args.number, signer, updates or None
    )
    mac_files.sign(app, signer)
    print(app)


def _commit() -> str:
    # An app says which commit it is, so it can't be made from changed files.
    changed = mac_files.run("git", "-C", str(REPOSITORY), "status", "--porcelain")
    if changed.strip():
        raise SystemExit(f"Commit these first:\n{changed}")
    return mac_files.run("git", "-C", str(REPOSITORY), "rev-parse", "HEAD").strip()


def install_packages(repository: Path, into: Path) -> None:
    """Install what `uv.lock` names, as ready-made files for Apple's chips.

    Each is checked against its hash there. One with no ready-made file for
    this Mac stops the packing.
    """
    wanted = into.with_suffix(".txt")
    wanted.write_text(
        mac_files.run(
            *("uv", "export", "--quiet", "--frozen", "--no-dev", "--no-emit-project"),
            *("--project", str(repository)),
        )
    )
    mac_files.run(
        *("uv", "pip", "install", "--quiet", "--require-hashes", "--only-binary=:all:"),
        *("--python-platform", "aarch64-apple-darwin", "--python-version", VERSION),
        *("--requirements", str(wanted), "--target", str(into)),
    )


def _fill(contents: Path, sources: Sources, version: Version) -> None:
    service = contents / "Resources" / "service"
    frameworks = contents / "Frameworks"
    frameworks.mkdir(exist_ok=True)
    lay_out(service, sources, version)
    put_agent(contents)
    put_licences(sources.packages, sources.python, contents / "Resources" / "licences")
    library = sources.python / "lib" / "libpython3.13.dylib"
    shutil.copyfile(library, frameworks / library.name)
    mac_files.move_compiled(service / PACKAGES, service / LIBRARY, frameworks)
    source = REPOSITORY / "mac" / "Front"
    mac_files.build_programs(source, sources.python, contents, version.number)
    # A library whose place was changed has a broken signature, and macOS ends
    # a program that loads one, so this Mac signs them before Python runs.
    for file in [*frameworks.iterdir(), *(contents / "Helpers").iterdir()]:
        if file.is_file():
            mac_files.run("codesign", "--force", "--sign", "-", str(file))
    compile_code(contents / "Helpers" / "lamplighter-python", service)


def compile_code(python: Path, service: Path) -> None:
    """Make the bytecode now, since nothing may be written in the app later.

    It is the kind that is never checked against its text. The paths in it are
    the app's own, and not those of the Mac it was made on.
    """
    subprocess.run(
        [
            *(str(python), "-m", "compileall", "-q", "-j", "0"),
            *("--invalidation-mode", "unchecked-hash"),
            *("-s", str(service), "-p", "Lamplighter", str(service / LIBRARY)),
        ],
        check=True,
    )


if __name__ == "__main__":
    main()
