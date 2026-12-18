"""The web sites and their sign-ins: listed, signed out of, and read again."""

from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters.browser import Site as SiteSetting
from lamplighter.adapters.browser.sign_ins import head_name, piece_name, sign_in_items
from lamplighter.app.link.sites import site_list
from lamplighter.app.link.wire_sites import SignInsKept, SiteParts
from lamplighter.ports.owner_records import (
    Site,
    SiteListParams,
    SiteListReturns,
    SiteSignOutParams,
    SiteTookSignInParams,
)
from tests.fake_clock import FakeClock
from tests.link.act_kit import Linked, linked, refused, run
from tests.made_up_keychain import MadeUpKeychain

SHOP = SiteSetting("shop", ("https://shop.example", "https://cdn.shop.example"), True)
NEWS = SiteSetting("news", ("https://news.example:8443/today",), True)
WIKI = SiteSetting("wiki", ("https://wiki.example",), False)
# A made-up sign-in, as the sign-in window would have kept it.
KEPT = '{"cookies": [{"name": "made_up", "value": "x", "domain": "shop.example"}]}'


@dataclass
class Bench:
    """The sites' parts on a made-up Keychain, and a link holding them."""

    keychain: MadeUpKeychain
    link: Linked
    requests: list[int]

    def listed(self) -> list[Site]:
        found = run(site_list(self.link.context, SiteListParams()))
        assert isinstance(found, SiteListReturns), found
        assert found.rev == self.link.mark("sites")
        return list(found.sites)

    def kept(self) -> dict[str, bool]:
        return {site.host: site.signed_in for site in self.listed()}

    def sign_out(self, host: str) -> object:
        params = SiteSignOutParams(host=host, request_id=self._request())
        return self.link.act("site.sign_out", params)

    def took_sign_in(self, host: str) -> object:
        params = SiteTookSignInParams(host=host, request_id=self._request())
        return self.link.act("site.took_sign_in", params)

    def _request(self) -> str:
        self.requests[0] += 1
        return f"req-{self.requests[0]}"


def plant(keychain: MadeUpKeychain, site: SiteSetting) -> None:
    for name, value in sign_in_items(site, KEPT):
        keychain.items[name] = value


def made_bench(folder: Path, *sites: SiteSetting) -> Bench:
    keychain = MadeUpKeychain()
    parts = SiteParts(sites, keychain, SignInsKept(keychain))
    return Bench(keychain, linked(folder, FakeClock(), parts), [0])


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    made = made_bench(tmp_path, SHOP, NEWS, WIKI)
    plant(made.keychain, SHOP)
    return made


def test_each_site_is_listed_by_its_first_origin_s_host(bench: Bench) -> None:
    assert bench.listed() == [
        Site(
            host="shop.example",
            signed_in=True,
            signed_in_since=None,
            sign_in_ends=None,
        ),
        Site(
            host="news.example",
            signed_in=False,
            signed_in_since=None,
            sign_in_ends=None,
        ),
        Site(
            host="wiki.example",
            signed_in=False,
            signed_in_since=None,
            sign_in_ends=None,
        ),
    ]


def test_the_keychain_is_read_once_and_never_for_a_site_with_no_sign_in(
    bench: Bench,
) -> None:
    bench.listed()
    assert bench.keychain.asked == [head_name(SHOP), head_name(NEWS)]
    bench.listed()
    bench.link.mark("sites")
    assert len(bench.keychain.asked) == 2


def test_a_locked_keychain_shows_no_sign_in(bench: Bench) -> None:
    bench.keychain.locked = True
    assert bench.kept()["shop.example"] is False


def test_a_sign_out_is_done_at_once_and_deletes_the_sign_in(bench: Bench) -> None:
    before = bench.link.mark("sites")
    # It takes power away: the request is the press.
    assert bench.sign_out("shop.example") == {"at_pos": 0}
    assert head_name(SHOP) not in bench.keychain.items
    assert piece_name(SHOP, 0) not in bench.keychain.items
    assert bench.kept()["shop.example"] is False
    assert bench.link.mark("sites") != before


def test_a_sign_out_with_nothing_kept_is_done(bench: Bench) -> None:
    assert bench.sign_out("news.example") == {"at_pos": 0}
    assert bench.kept()["news.example"] is False


def test_a_sign_out_the_keychain_refused_says_so_and_shows_what_is_kept(
    tmp_path: Path,
) -> None:
    # The head is not deleted: the sign-in still reads.
    whole = made_bench(tmp_path / "whole", SHOP)
    plant(whole.keychain, SHOP)
    whole.keychain.refuse = frozenset({head_name(SHOP)})
    found = refused(whole.sign_out("shop.example"), "bad_request")
    assert "Not deleted." in found.message.text
    assert whole.kept()["shop.example"] is True
    # The head went first and a piece stayed: the sign-in no longer reads.
    part_way = made_bench(tmp_path / "part", SHOP)
    plant(part_way.keychain, SHOP)
    assert part_way.kept()["shop.example"] is True
    part_way.keychain.refuse = frozenset({piece_name(SHOP, 0)})
    refused(part_way.sign_out("shop.example"), "bad_request")
    assert part_way.kept()["shop.example"] is False


def test_a_sign_in_kept_at_the_mac_shows_once_you_say_you_took_it(
    bench: Bench,
) -> None:
    assert bench.kept()["news.example"] is False
    plant(bench.keychain, NEWS)
    # Held until you say so: the list reads no Keychain on its own.
    assert bench.kept()["news.example"] is False
    before = bench.link.mark("sites")
    assert bench.took_sign_in("news.example") == {"at_pos": 0}
    assert bench.kept()["news.example"] is True
    assert bench.link.mark("sites") != before


def test_a_host_no_site_opens_on_is_no_such_site(bench: Bench) -> None:
    refused(bench.sign_out("cdn.shop.example"), "no_such")
    refused(bench.took_sign_in("other.example"), "no_such")


def test_two_sites_on_one_host_are_both_listed_and_neither_is_named(
    tmp_path: Path,
) -> None:
    other = SiteSetting("shop_admin", ("https://shop.example/admin",), True)
    made = made_bench(tmp_path, SHOP, other)
    assert [site.host for site in made.listed()] == ["shop.example"] * 2
    for found in (made.sign_out("shop.example"), made.took_sign_in("shop.example")):
        assert refused(found, "bad_request").message.text == (
            "The sites shop and shop_admin both open on shop.example. Give one"
            " of them another first origin in the settings."
        )
