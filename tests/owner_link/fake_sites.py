"""The capability `sites` on the fake service: two made-up sites, one signed in.

The fake sends no challenge, so a sign-out is done at once. Telling it you
signed in marks the site signed in, as the sign-in window would have kept
one.
"""

from collections.abc import Mapping
from typing import TYPE_CHECKING

from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    Site,
    SiteListParams,
    SiteListReturns,
    SiteSignOutParams,
    SiteSignOutReturns,
    SiteTookSignInParams,
    SiteTookSignInReturns,
)

if TYPE_CHECKING:
    from tests.owner_link.fake import FakeService, Handler


def sites_calls(service: "FakeService") -> Mapping[str, "Handler"]:
    """Give the fake's handler of each call of `sites`."""
    kept = {"shop.example.com": True, "news.example.org": False}

    async def listed(params: SiteListParams) -> SiteListReturns:
        del params
        sites = tuple(
            Site(host=host, signed_in=signed, signed_in_since=None, sign_in_ends=None)
            for host, signed in kept.items()
        )
        rev = ",".join(f"{host}={signed}" for host, signed in kept.items())
        return SiteListReturns(sites=sites, rev=rev, at_pos=len(service.world.changes))

    def moved(host: str, signed: bool) -> int | Refusal:
        if host not in kept:
            return refusal("no_such", f"No site opens on {host}.")
        if kept[host] != signed:
            kept[host] = signed
            service.world.changes.append({"site_signed_in": [host, signed]})
        return len(service.world.changes)

    async def sign_out(params: SiteSignOutParams) -> SiteSignOutReturns | Refusal:
        at_pos = moved(params.host, False)
        return (
            at_pos if isinstance(at_pos, Refusal) else SiteSignOutReturns(at_pos=at_pos)
        )

    async def took(params: SiteTookSignInParams) -> SiteTookSignInReturns | Refusal:
        at_pos = moved(params.host, True)
        if isinstance(at_pos, Refusal):
            return at_pos
        return SiteTookSignInReturns(at_pos=at_pos)

    return {"site.list": listed, "site.sign_out": sign_out, "site.took_sign_in": took}
