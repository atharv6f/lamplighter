"""What the capability `sites` is given: the sites to read, and their sign-ins."""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass

from lamplighter.adapters.browser import Site, sign_in_kept
from lamplighter.app.link.own_parts import WireSources
from lamplighter.ports import SecretStore


@dataclass(frozen=True)
class SiteSecrets:
    """The store the sites' sign-ins are kept in, built by `app/main.py`."""

    secrets: SecretStore


class SignInsKept:
    """Whether a sign-in is kept for each site, read once and then held.

    Each read starts the Keychain's program, one process for each site,
    so a site's state is read the first time it is asked for and again
    only when you sign out of it or tell the service you signed in. A
    sign-in kept or removed at the Mac by hand shows once the service
    starts again.
    """

    def __init__(self, secrets: SecretStore) -> None:
        """Read through `secrets`, holding nothing yet."""
        self._secrets = secrets
        self._held: dict[str, bool] = {}

    async def of(self, sites: tuple[Site, ...]) -> Mapping[str, bool]:
        """Give whether a sign-in is kept for each site, by its name."""
        for site in sites:
            if site.name not in self._held:
                self._held[site.name] = await self._read(site)
        return {site.name: self._held[site.name] for site in sites}

    async def read_again(self, site: Site) -> None:
        """Read the site's state from the Keychain again, and hold it."""
        self._held[site.name] = await self._read(site)

    async def _read(self, site: Site) -> bool:
        # A site a reader never signs in to keeps no sign-in, and is not
        # read. The Keychain's program blocks, so it runs in a thread.
        if not site.signed_in:
            return False
        return await asyncio.to_thread(sign_in_kept, self._secrets, site)


@dataclass(frozen=True)
class SiteParts:
    """The sites of the settings the process started with, and their sign-ins.

    `sites` is empty for settings with no browser section. `secrets` is
    where a sign-out deletes a sign-in.
    """

    sites: tuple[Site, ...]
    secrets: SecretStore
    kept: SignInsKept


def wire_sites(sources: WireSources) -> SiteParts | None:
    """Give the parts on the Keychain `app/main.py` built, or None with none.

    The reader gets them too: `site.list` only reads the Keychain.
    """
    built = sources.built.find(SiteSecrets)
    if built is None:
        return None
    browser = sources.config.browser
    sites = () if browser is None else tuple(browser.sites)
    return SiteParts(sites, built.secrets, SignInsKept(built.secrets))
