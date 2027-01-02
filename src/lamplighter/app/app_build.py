"""The Mac app that is built on this Mac: where it is, and how a new one replaces it.

An app that is given out ready made has no clone beside it. Its own updater
replaces it whole, with the service inside, and none of this runs.
"""

import plistlib
import shutil
from pathlib import Path
from typing import cast

from lamplighter.app.service_commands import Mac, ran_well, refused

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
# The first time, uv puts the packages that signing needs in the new version's
# folder. Apple's server gives each signature its time.
SIGN_S = 600.0
START_S = 30.0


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
    # macOS keeps what you allowed the app, and its key in the security chip, for
    # apps with the same signer. The new version signs itself: it knows its parts.
    sign = ["uv", "run", "--locked", "--no-dev", "python", "-m"]
    sign += ["scripts.pack.sign_like", str(built), str(app)]
    if not ran_well(mac, sign, tree, SIGN_S):
        return None
    # A right signature is not enough: macOS may still refuse a part inside,
    # which would leave you with an app that ends as it starts.
    return built if ran_well(mac, ["make", "mac-app-starts"], tree, START_S) else None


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
