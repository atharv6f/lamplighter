"""Makes a version for people to download, and publishes nothing.

    uv run python -m scripts.pack.release --version 1.5 --number 12 --sign ID --key KEY

It builds and packs the app, has Apple check it, puts it in a disk image that
Apple checks too, and signs the list of versions. What it made is in
`mac/build/release`. It runs on the one Mac that holds the Developer ID, the
sign-in for Apple's check and the key of the list. All three stay in its
Keychain.

`--sign` is the Developer ID's name or fingerprint, and `--key` the public half
of the list's key.
"""

import argparse
import json
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from scripts.pack.__main__ import INTO, REPOSITORY
from scripts.pack.mac_files import run
from scripts.pack.signer import find_signer

RELEASE = REPOSITORY / "mac" / "build" / "release"
LIST = "versions.xml"
_PAGE = "https://github.com/atharv6f/lamplighter/releases"
# GitHub sends this to the newest version's own list.
ADDRESS = f"{_PAGE}/latest/download/{LIST}"
# What `xcrun notarytool store-credentials` was told to keep the sign-in under.
SIGN_IN = "lamplighter"
# Xcode fetches Sparkle with the tool that signs its lists.
_LIST_TOOL = (
    REPOSITORY / "mac/build/derived/SourcePackages/artifacts/sparkle/Sparkle/bin"
) / "generate_appcast"

type Run = Callable[..., str]


@dataclass(frozen=True)
class Release:
    """One version: what people see, its whole number, and who signs it.

    `identity` is the fingerprint of the certificate.
    """

    version: str
    number: int
    identity: str
    public_key: str

    @property
    def image(self) -> str:
        """The name of the file people download."""
        return f"Lamplighter-{self.version}.dmg"


def main() -> None:
    """Make the version, and say where it is."""
    parser = argparse.ArgumentParser(prog="scripts.pack.release")
    parser.add_argument("--version", required=True)
    parser.add_argument("--number", required=True, type=int)
    parser.add_argument("--sign", required=True, metavar="IDENTITY")
    parser.add_argument("--key", required=True, metavar="PUBLIC_KEY")
    args = parser.parse_args()
    signer = find_signer(args.sign, run)
    if signer.team is None:
        parser.error("only a Developer ID makes an app that opens on other Macs")
    make(Release(args.version, args.number, signer.identity, args.key), RELEASE)


def make(release: Release, into: Path, run: Run = run) -> None:
    """Make the image and the list in `into`, which is emptied first.

    Any step that fails ends it, so what is there at the end passed all of them.
    """
    shutil.rmtree(into, ignore_errors=True)
    into.mkdir(parents=True)
    run("make", "-C", str(REPOSITORY), "mac-app")
    run(
        *("uv", "run", "--project", str(REPOSITORY), "python", "-m", "scripts.pack"),
        *("--version", release.version, "--number", str(release.number)),
        *("--sign", release.identity),
        *("--updates", ADDRESS, "--key", release.public_key),
    )
    run("sh", str(REPOSITORY / "scripts" / "pack" / "check_packed.sh"))
    app = INTO / "Lamplighter.app"
    have_app_checked(app, run)
    image = into / release.image
    make_image(app, image, release.identity, run)
    have_checked(image, run)
    run("xcrun", "stapler", "staple", str(image))
    sign_list(release, into, run)
    print(f"{image}\n{into / LIST}\nNothing is published.")


def have_app_checked(app: Path, run: Run) -> None:
    """Send the app to Apple's check, and fix the answer to it.

    With the answer in it the app opens on a Mac that is offline.
    """
    with tempfile.TemporaryDirectory() as made:
        # Apple takes an archive, and the answer goes on the app itself.
        archive = Path(made) / "Lamplighter.zip"
        run("ditto", "-c", "-k", "--keepParent", str(app), str(archive))
        have_checked(archive, run)
    run("xcrun", "stapler", "staple", str(app))
    run("spctl", "--assess", "--type", "execute", str(app))


def have_checked(file: Path, run: Run) -> None:
    """Send a file to Apple's check, and wait. Ends the run on any other answer.

    Apple's program scans it and answers in minutes. Nothing becomes public.
    """
    signed_in = ("--keychain-profile", SIGN_IN)
    said = run(
        *("xcrun", "notarytool", "submit", str(file), *signed_in),
        *("--wait", "--output-format", "json"),
    )
    answer = json.loads(said)
    if answer.get("status") != "Accepted":
        why = run("xcrun", "notarytool", "log", str(answer.get("id")), *signed_in)
        raise SystemExit(f"Apple did not accept {file.name}:\n{said}\n{why}")


def make_image(app: Path, image: Path, identity: str, run: Run) -> None:
    """Put the app in a disk image, beside a link to the Applications folder."""
    with tempfile.TemporaryDirectory() as made:
        folder = Path(made)
        # Apple's own copy keeps the signature and the answer on the app whole.
        run("ditto", str(app), str(folder / app.name))
        (folder / "Applications").symlink_to("/Applications")
        run(
            *("hdiutil", "create", "-quiet", "-volname", "Lamplighter"),
            *("-srcfolder", str(folder), "-format", "ULFO", str(image)),
        )
    run("codesign", "--sign", identity, "--timestamp", str(image))


def sign_list(release: Release, into: Path, run: Run) -> None:
    """Write the list that names this version alone, signed with its key.

    An app only ever goes to the newest version, so no other is in it.
    """
    run(
        *(str(_LIST_TOOL), "--maximum-deltas", "0"),
        *("--download-url-prefix", f"{_PAGE}/download/v{release.version}/"),
        *("-o", str(into / LIST), str(into)),
    )
    text = (into / LIST).read_text(encoding="utf-8")
    # Every app refuses a list with no signature, so none may go out.
    if "sparkle:edSignature" not in text or "sparkle-signatures" not in text:
        raise SystemExit(f"{LIST} is not signed. Is its key in this Mac's Keychain?")


if __name__ == "__main__":
    main()
