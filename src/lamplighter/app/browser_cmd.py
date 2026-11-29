"""The `browser` commands: pull the images, list the sites, sign in and out, sweep.

Signing in is where you type into a site's own window, so it is a
terminal command only. A sign-in's values are never printed: only how
many cookies and stored origins it kept.
"""

import asyncio
from dataclasses import dataclass
from typing import TextIO

from lamplighter.adapters.browser import (
    MOST_STATE_BYTES,
    BrowserSettings,
    DockerRunner,
    Site,
    delete_sign_in,
    pull_images,
    save_sign_in,
    sign_in_kept,
    sweep_browsers,
)
from lamplighter.app.sign_in_window import Window, missing_program, saved_state
from lamplighter.core import escaped
from lamplighter.ports import Failure, SecretStore


@dataclass(frozen=True, slots=True)
class BrowserParts:
    """What the commands need. `app/main.py` builds these.

    `pulling` runs `docker` with time enough to fetch an image, and
    `docker` with the short limit of the sweep. `owner` and `token` are
    this process's, which has no browser of its own.
    """

    settings: BrowserSettings
    secrets: SecretStore
    pulling: DockerRunner
    docker: DockerRunner
    window: Window
    owner: int
    token: str
    out: TextIO
    errors: TextIO


def browser_pull(parts: BrowserParts) -> int:
    """Fetch the browser's and the guard's images, which a reader needs."""
    failed = asyncio.run(pull_images(parts.pulling, parts.settings))
    if failed is not None:
        return _said(failed, parts)
    print("Pulled the browser's image and the guard's.", file=parts.out)
    return 0


def browser_sites(parts: BrowserParts) -> int:
    """List each site, its origins, and whether a sign-in is kept for it."""
    if not parts.settings.sites:
        print(
            "The settings have no sites. A reader that names no site reads the"
            " public web.",
            file=parts.out,
        )
    for site in parts.settings.sites:
        print(
            f"{site.name}: {', '.join(site.origins)}. {_kept(site, parts)}",
            file=parts.out,
        )
    return 0


def browser_sign_in(name: str, parts: BrowserParts) -> int:
    """Open a window on the site for you to sign in, and keep what it saves."""
    site = _site(name, parts)
    if site is None:
        return 1
    if not site.signed_in:
        print(
            f"The site {name} is not one a reader signs in to. Set signed_in ="
            " true for it in the settings first.",
            file=parts.errors,
        )
        return 1
    missing = missing_program(parts.window)
    if missing is not None:
        return _said(missing, parts)
    print(
        f"A window opens on {site.origins[0]}. Sign in there, then close the window.",
        file=parts.out,
    )
    written = saved_state(parts.window, site.origins[0], MOST_STATE_BYTES)
    if isinstance(written, Failure):
        return _said(written, parts)
    saved = save_sign_in(parts.secrets, site, written)
    if isinstance(saved, Failure):
        return _said(saved, parts)
    print(
        f"Saved your sign-in to {name}: {saved.cookies} cookies and"
        f" {saved.origins} stored origins. A reader that names this site"
        " loads it.",
        file=parts.out,
    )
    return 0


def browser_sign_out(name: str, parts: BrowserParts) -> int:
    """Delete every Keychain item of the site's sign-in."""
    site = _site(name, parts)
    if site is None:
        return 1
    removed = delete_sign_in(parts.secrets, site)
    if removed is not None:
        return _said(removed, parts)
    print(f"Removed your sign-in to {name}.", file=parts.out)
    return 0


def browser_sweep(parts: BrowserParts) -> int:
    """Remove the containers and networks browsers of ended processes left."""
    swept = asyncio.run(sweep_browsers(parts.docker, parts.owner, parts.token))
    if swept.removed:
        print(
            f"Removed what earlier browsers left: {', '.join(swept.removed)}.",
            file=parts.out,
        )
    elif not swept.failed:
        print("Earlier browsers left nothing.", file=parts.out)
    if swept.failed:
        print(
            f"These could not be removed: {', '.join(swept.failed)}. Run"
            " lamplighter browser sweep again.",
            file=parts.errors,
        )
        return 1
    return 0


def _kept(site: Site, parts: BrowserParts) -> str:
    if not site.signed_in:
        return "A reader of it signs in to nothing."
    if sign_in_kept(parts.secrets, site):
        return "A sign-in is kept for it."
    # The Keychain does not tell a locked Keychain from a missing item.
    return (
        "No sign-in to it can be read: none is kept, or the Keychain is"
        f" locked. Run lamplighter browser sign-in {site.name} to keep one."
    )


def _site(name: str, parts: BrowserParts) -> Site | None:
    found = next((site for site in parts.settings.sites if site.name == name), None)
    if found is None:
        print(f"The settings have no site named {escaped(name)}.", file=parts.errors)
    return found


def _said(failed: Failure, parts: BrowserParts) -> int:
    # Docker's and the Keychain's words are escaped, so none can move the
    # cursor.
    print(escaped(failed.message), file=parts.errors)
    return 1
