"""The Mac app that is built on this Mac: where it is, and how a new one replaces it.

An app that is given out ready made has no clone beside it. Its own updater
replaces it whole, with the service inside, and none of this runs.
"""

import plistlib
import re
import shutil
from pathlib import Path
from typing import cast

from lamplighter.adapters import HELPER
from lamplighter.app.service_commands import Mac, ran_well, refused, said_failed

# Where `make mac-app` puts the app, in the clone it builds.
APP = Path("mac") / "build" / "Lamplighter.app"
# The new version's own folder in the app's clone. It is kept between
# updates, so the next build compiles only what changed.
NEXT = Path("mac") / "build" / "next"
# The app that was replaced. Its name does not end in `.app`, so macOS does
# not take it for a second Lamplighter.
REPLACED = "Lamplighter-replaced"
GIT_S = 120.0
# A first build compiles everything: about 3 minutes on an M5 Pro, and far
# longer on the slowest Mac macOS 26 runs on.
BUILD_S = 1500.0
# Apple's server gives the signature its time.
SIGN_S = 120.0
LIST_S = 30.0


def built_app(clone: Path) -> Path | None:
    """Give the app built in this clone, or None when there is none."""
    app = clone / APP
    old = app.with_name(REPLACED)
    if not app.exists() and old.exists():
        # An update was cut off right after it put the old app aside.
        old.rename(app)
    return app if app.is_dir() else None


def app_revision(app: Path) -> str | None:
    """Give the commit an app was built from, or None when it does not say."""
    return _said(app, "LamplighterRevision")


def _said(app: Path, key: str) -> str | None:
    try:
        with (app / "Contents" / "Info.plist").open("rb") as file:
            values: object = plistlib.load(file)
    except (OSError, plistlib.InvalidFileException):
        return None
    if not isinstance(values, dict):
        return None
    value = cast(dict[str, object], values).get(key)
    return value if isinstance(value, str) else None


def next_app(mac: Mac, clone: Path, app: Path, revision: str) -> Path | None:
    """Build and sign the app of a commit apart from the one in use, or say why not.

    The commit must be in the clone. The app gets the clone as its checkout,
    since that is where it runs its commands from once it is in place, and
    the id, the name and the signature of the app it will replace.
    """
    tree = clone / NEXT
    if not _checked_out(mac, clone, tree, revision):
        return None
    given = [f"APP_CHECKOUT={clone}", f"APP_REVISION={revision}"]
    # macOS keeps the app's switches, and what you allowed it, under its id.
    for word, key in (("APP_ID", "CFBundleIdentifier"), ("APP_NAME", "CFBundleName")):
        said = _said(app, key)
        if said is not None:
            given.append(f"{word}={said}")
    if not ran_well(mac, ["make", "mac-app", *given], tree, BUILD_S):
        return None
    built = tree / APP
    return built if _signed_like(mac, built, app) else None


def put_in_place(mac: Mac, built: Path, app: Path) -> bool:
    """Put a built app where the one in use is, or say why it stays.

    The replaced app is kept until the next update, since the app that is
    still open reads its own files until it is opened again.
    """
    old = app.with_name(REPLACED)
    try:
        if old.exists():
            shutil.rmtree(old)
        app.rename(old)
        try:
            built.rename(app)
        except OSError:
            old.rename(app)
            raise
    except OSError as error:
        why = f"The new app could not be put at {app}: {error.strerror}."
        refused(mac, "write_failed", why)
        return False
    mac.out.write(f"Updated the app at {app}.\n")
    return True


def _checked_out(mac: Mac, clone: Path, tree: Path, revision: str) -> bool:
    if (tree / ".git").exists():
        # Whatever a build that was cut off left in the files is dropped.
        line = ["git", "checkout", "--quiet", "--force", "--detach", revision]
        return ran_well(mac, line, tree, GIT_S)
    # The folder may have been deleted by hand, which git does not notice.
    if not ran_well(mac, ["git", "worktree", "prune"], clone, GIT_S):
        return False
    line = ["git", "worktree", "add", "--quiet", "--detach", str(tree), revision]
    return ran_well(mac, line, clone, GIT_S)


def _signed_like(mac: Mac, built: Path, app: Path) -> bool:
    # macOS keeps what you allowed the app, and its key in the security chip,
    # for apps with the same signature, so the new app must have the old one's.
    asked = ["codesign", "-dvv", str(app)]
    ran = mac.run(asked, None, SIGN_S)
    if ran.status != 0:
        said_failed(mac, asked, ran, SIGN_S)
        return False
    signers = [
        line.removeprefix("Authority=")
        for line in ran.output.splitlines()
        if line.startswith("Authority=")
    ]
    if signers:
        # The first is the app's own signer. The rest vouch for it.
        signer = _one_of_that_name(mac, signers[0])
        sign = ["codesign", "--force", "--timestamp", "--options", "runtime"]
        # The app inside comes first: the outer signature covers it. It keeps
        # its one entitlement, without which macOS never asks you about it.
        keeping = [*sign, "--preserve-metadata=entitlements", "--sign", signer]
        inside = built / HELPER
        if inside.is_dir() and not ran_well(mac, [*keeping, str(inside)], None, SIGN_S):
            return False
        if not ran_well(mac, [*sign, "--sign", signer, str(built)], None, SIGN_S):
            return False
    # With no signer the app is signed for this Mac only, as a build is.
    verify = ["codesign", "--verify", "--deep", "--strict", str(built)]
    return ran_well(mac, verify, None, SIGN_S)


def _one_of_that_name(mac: Mac, name: str) -> str:
    """Give the fingerprint of a valid certificate with this name.

    A certificate is renewed under the same name, and `codesign` refuses a name
    that two have. Any of them will do: macOS knows an app by its signer's team.
    With none the name is given back, and `codesign` says what is wrong with it.
    """
    asked = ["security", "find-identity", "-v", "-p", "codesigning"]
    line = rf'^ *\d+\) ([0-9A-F]{{40}}) "{re.escape(name)}"$'
    found = re.search(line, mac.run(asked, None, LIST_S).output, re.MULTILINE)
    return found[1] if found else name
