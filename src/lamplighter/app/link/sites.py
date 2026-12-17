"""The capability `sites`: the web sites a reader may open, and your sign-ins to them.

The sites are the settings' `[browser.sites]`, as the process read them at
its start. A call names a site by the host of its first origin, which is
the page the sign-in window opens on. A sign-in is a set of Keychain
items; the Keychain keeps no time, so no sign-in has a known start or end.

What a handler expects to fail, and what each becomes:
- No site has the host: `no_such`.
- Two sites open on the host: `bad_request`, with the line that says to
  give one of them another first origin.
- The Keychain refuses to delete an item: `bad_request`, with its words.
  The state held is read again first, so the list shows what is kept.
"""

import asyncio
import hashlib
from collections.abc import Awaitable, Callable, Mapping
from urllib.parse import urlsplit

from lamplighter.adapters.browser import Site as SiteSetting
from lamplighter.adapters.browser import delete_sign_in
from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.wire_sites import SiteParts
from lamplighter.core import escaped
from lamplighter.ports import Failure, canonical_json
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CollectionName,
    Rev,
    Site,
    SiteListParams,
    SiteListReturns,
    SiteSignOutParams,
    SiteSignOutReturns,
    SiteTookSignInParams,
    SiteTookSignInReturns,
)


def site_host(site: SiteSetting) -> str:
    """Give the host a call names the site by: its first origin's."""
    return urlsplit(site.origins[0]).hostname or site.origins[0]


def sites_mark(sites: tuple[SiteSetting, ...], kept: Mapping[str, bool]) -> Rev:
    """Give the mark of the sites: each one's host, and whether a sign-in is kept.

    A sign-in's end would be in it too, but the Keychain keeps none, so
    whether one is kept stands in for it: a sign-out moves the mark.
    """
    shown = [[site_host(site), kept[site.name]] for site in sites]
    return hashlib.sha256(canonical_json(shown).encode("utf-8")).hexdigest()


async def site_list(
    context: LinkContext, params: SiteListParams
) -> SiteListReturns | Failure:
    """Give each site, and whether a sign-in is kept for it."""
    del params
    parts = context.own.get(SiteParts)
    kept = await parts.kept.of(parts.sites)
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    return SiteListReturns(
        sites=tuple(_record(site, kept[site.name]) for site in parts.sites),
        rev=sites_mark(parts.sites, kept),
        at_pos=at_pos,
    )


async def site_sign_out(
    context: LinkContext, params: SiteSignOutParams, client: str
) -> Plan | Refusal | Failure:
    """Plan deleting the site's sign-in from the Keychain.

    A site with none kept is signed out already: the delete finds nothing,
    so a repeat after a kill ends the same.
    """
    del client
    parts = context.own.get(SiteParts)
    site = _named(parts.sites, params.host)
    if isinstance(site, Refusal):
        return site
    kept = await parts.kept.of(parts.sites)
    return Plan(
        way=Written(_signed_out(parts, site)), state=sites_mark(parts.sites, kept)
    )


async def site_took_sign_in(
    context: LinkContext, params: SiteTookSignInParams, client: str
) -> Plan | Refusal | Failure:
    """Plan reading the site's sign-in again, after you signed in at the Mac.

    A reader loads a sign-in from the Keychain when it starts, so the held
    state is all there is to change.
    """
    del client
    parts = context.own.get(SiteParts)
    site = _named(parts.sites, params.host)
    if isinstance(site, Refusal):
        return site
    kept = await parts.kept.of(parts.sites)
    return Plan(
        way=Written(_read_again(parts, site)), state=sites_mark(parts.sites, kept)
    )


def _signed_out(parts: SiteParts, site: SiteSetting) -> Callable[[], Awaitable[object]]:
    async def write() -> object:
        removed = await asyncio.to_thread(delete_sign_in, parts.secrets, site)
        # Read again whatever the delete gave: the head goes first, so a
        # delete that failed part way may still have ended the sign-in.
        await parts.kept.read_again(site)
        if removed is not None:
            return refusal("bad_request", escaped(removed.message))
        return SiteSignOutReturns(at_pos=0)

    return write


def _read_again(parts: SiteParts, site: SiteSetting) -> Callable[[], Awaitable[object]]:
    async def write() -> object:
        await parts.kept.read_again(site)
        return SiteTookSignInReturns(at_pos=0)

    return write


def _named(sites: tuple[SiteSetting, ...], host: str) -> SiteSetting | Refusal:
    # Each site whose first origin is on the host. Two can be, since the
    # settings name a site by its name, not by its host.
    found = [site for site in sites if site_host(site) == host]
    if not found:
        return refusal("no_such", f"No site opens on {escaped(host)}.")
    if len(found) > 1:
        names = " and ".join(site.name for site in found)
        return refusal(
            "bad_request",
            f"The sites {names} both open on {escaped(host)}. Give one of them"
            " another first origin in the settings.",
        )
    return found[0]


def _record(site: SiteSetting, kept: bool) -> Site:
    return Site(
        host=site_host(site),
        signed_in=kept,
        signed_in_since=None,
        sign_in_ends=None,
    )


async def _sites_rev(context: LinkContext) -> Rev | Failure:
    # A link with no sites' parts, such as a test's, has no sites.
    parts = context.own.find(SiteParts)
    if parts is None:
        return sites_mark((), {})
    return sites_mark(parts.sites, await parts.kept.of(parts.sites))


READS: Mapping[str, ReadHandler] = {"site.list": site_list}

ACTS: Mapping[str, ActRow] = {
    "site.sign_out": ActRow(handler=site_sign_out),
    "site.took_sign_in": ActRow(handler=site_took_sign_in),
}

MARKS: Mapping[CollectionName, MarkOf] = {"sites": _sites_rev}
