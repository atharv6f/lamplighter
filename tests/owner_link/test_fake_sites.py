"""The fake's sites: what the app sees from a list, a sign-out and a sign-in."""

from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    SiteListParams,
    SiteListReturns,
    SiteSignOutParams,
    SiteTookSignInParams,
)
from tests.owner_link.fake import FakeService
from tests.owner_link.test_fake_repos import answer


def kept(service: FakeService) -> dict[str, bool]:
    listed = answer(service.handlers["site.list"], SiteListParams())
    assert isinstance(listed, SiteListReturns)
    return {site.host: site.signed_in for site in listed.sites}


def test_one_site_is_signed_in_and_each_move_shows_in_the_list() -> None:
    service = FakeService()
    assert kept(service) == {"shop.example.com": True, "news.example.org": False}
    out = SiteSignOutParams(host="shop.example.com", request_id="r1")
    answer(service.handlers["site.sign_out"], out)
    took = SiteTookSignInParams(host="news.example.org", request_id="r2")
    answer(service.handlers["site.took_sign_in"], took)
    assert kept(service) == {"shop.example.com": False, "news.example.org": True}
    assert service.world.changes == [
        {"site_signed_in": ["shop.example.com", False]},
        {"site_signed_in": ["news.example.org", True]},
    ]


def test_a_host_the_fake_does_not_have_is_no_such_site() -> None:
    service = FakeService()
    found = answer(
        service.handlers["site.sign_out"],
        SiteSignOutParams(host="other.example", request_id="r1"),
    )
    assert isinstance(found, Refusal) and found.reason == "no_such"
