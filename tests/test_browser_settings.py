"""The browser's section: what it reads, what it refuses, and its record form."""

import tomllib
from typing import Any

import pytest

from lamplighter.adapters.browser import BrowserSettings, Site
from lamplighter.app.browser_settings import (
    browser_table,
    check_browser_cap,
    read_browser,
    read_browser_behaviour,
    read_browser_place,
    with_place,
)
from tests.settings_text import BROWSER


def section() -> dict[str, Any]:
    return tomllib.loads(BROWSER)["browser"]


def with_setting(name: str, value: Any) -> dict[str, Any]:
    return {**section(), name: value}


def with_site(name: str, site: Any) -> dict[str, Any]:
    return {**section(), "sites": {name: site}}


def with_origins(origins: Any) -> dict[str, Any]:
    return with_site("docs", {"origins": origins})


def refusal(table: object) -> str:
    with pytest.raises(ValueError) as refused:
        read_browser(table)
    return str(refused.value)


def test_the_section_is_read_with_its_sites_in_name_order() -> None:
    assert read_browser(section()) == BrowserSettings(
        image="made-up/browser@sha256:" + "a" * 64,
        guard_image="made-up/guard:1.0@sha256:" + "b" * 64,
        result_cap_chars=12_000,
        page_seconds=30,
        action_ms=5_000,
        life_minutes=60,
        net_cap_mb=200,
        restarts=2,
        chromium_sandbox=True,
        docker="/usr/local/bin/docker",
        node="/opt/made-up/bin/node",
        refused_networks=("203.0.113.7/32",),
        sites=(
            Site("docs", ("https://docs.example.com",), signed_in=False),
            Site(
                "mail",
                ("https://mail.example.com", "https://login.example.com"),
                signed_in=True,
            ),
        ),
    )
    written_backwards = {
        **section(),
        "sites": dict(reversed(section()["sites"].items())),
    }
    assert read_browser(written_backwards) == read_browser(section())


def test_a_section_with_no_sites_has_none() -> None:
    table = section()
    del table["sites"]
    assert read_browser(table).sites == ()


@pytest.mark.parametrize(
    ("name", "value", "said"),
    [
        ("image", "made-up/browser:1.0", "browser.image must be an image's name"),
        ("image", "made-up/browser@sha256:" + "A" * 64, "browser.image must be"),
        ("guard_image", "made-up@sha256:" + "a" * 63, "browser.guard_image must"),
        ("guard_image", 1, "browser.guard_image must"),
        ("result_cap_chars", 1_999, "from 2000 to 30000"),
        ("result_cap_chars", 30_001, "from 2000 to 30000"),
        ("page_seconds", 4, "from 5 to 120"),
        ("page_seconds", 30.0, "from 5 to 120"),
        ("action_ms", 30_001, "from 500 to 30000"),
        ("life_minutes", 721, "from 5 to 720"),
        ("net_cap_mb", 9, "from 10 to 2000"),
        ("restarts", True, "from 0 to 5"),
        ("restarts", 6, "from 0 to 5"),
        ("chromium_sandbox", "yes", "chromium_sandbox must be true or false"),
        ("docker", "docker", "browser.docker must be an absolute path"),
        ("node", 1, "browser.node must be an absolute path"),
        ("refused_networks", "203.0.113.7/32", "IPv4 networks in CIDR form"),
        ("refused_networks", ["203.0.113.7"], "IPv4 networks in CIDR form"),
        ("refused_networks", ["203.0.113.7/24"], "IPv4 networks in CIDR form"),
        ("refused_networks", ["2001:db8::/32"], "IPv4 networks in CIDR form"),
        ("refused_networks", ["10.0.0.0/8"] * 51, "IPv4 networks in CIDR form"),
        ("refused_networks", ["10.0.0.0/255.0.0.0"], "IPv4 networks in CIDR form"),
        ("refused_networks", ["10.0.0.0/0.255.255.255"], "IPv4 networks in CIDR form"),
        ("refused_networks", ["10.0.0.0/08"], "IPv4 networks in CIDR form"),
        ("refused_networks", ["10.0.0.0/33"], "IPv4 networks in CIDR form"),
        ("made_up", 1, "browser: made_up is not a setting of this section"),
    ],
)
def test_a_setting_out_of_its_rule_is_refused(name: str, value: Any, said: str) -> None:
    assert said in refusal(with_setting(name, value))


def test_the_edges_of_each_range_are_taken() -> None:
    low = {
        "result_cap_chars": 2_000,
        "page_seconds": 5,
        "action_ms": 500,
        "life_minutes": 5,
        "net_cap_mb": 10,
        "restarts": 0,
    }
    high = {
        "result_cap_chars": 30_000,
        "page_seconds": 120,
        "action_ms": 30_000,
        "life_minutes": 720,
        "net_cap_mb": 2_000,
        "restarts": 5,
    }
    for edge in (low, high):
        read = read_browser({**section(), **edge})
        assert {name: getattr(read, name) for name in edge} == edge


def test_the_most_of_each_list_is_taken() -> None:
    networks = [f"10.0.{n}.0/24" for n in range(50)]
    assert (
        len(read_browser(with_setting("refused_networks", networks)).refused_networks)
        == 50
    )
    assert read_browser(
        with_setting("refused_networks", ["0.0.0.0/0"])
    ).refused_networks
    origins = [f"https://s{n}.example" for n in range(20)]
    (site,) = read_browser(with_origins(origins)).sites
    assert len(site.origins) == 20
    name = "d" * 32
    (named,) = read_browser(with_site(name, {"origins": ["https://a.example"]})).sites
    assert named.name == name


def test_a_missing_setting_is_named() -> None:
    table = section()
    del table["page_seconds"]
    assert refusal(table) == "browser.page_seconds is missing"
    assert refusal([]) == "browser: the section must be a table"


@pytest.mark.parametrize(
    ("name", "site", "said"),
    [
        ("Docs", {"origins": ["https://a.example"]}, "must be a small letter"),
        ("1docs", {"origins": ["https://a.example"]}, "must be a small letter"),
        ("d" * 33, {"origins": ["https://a.example"]}, "must be a small letter"),
        ("docs", "https://a.example", "browser.sites.docs must be a table"),
        ("docs", {"origins": ["https://a.example"], "cookies": 1}, "cookies is not"),
        ("docs", {"origins": ["https://a.example"], "signed_in": 1}, "true or false"),
        ("docs", {}, "must be a list of 1 to 20 origins"),
    ],
)
def test_a_site_out_of_its_rule_is_refused(name: str, site: Any, said: str) -> None:
    assert said in refusal(with_site(name, site))


def test_at_most_twenty_sites_are_taken() -> None:
    sites = {f"site{n}": {"origins": [f"https://s{n}.example"]} for n in range(21)}
    assert "at most 20 sites" in refusal({**section(), "sites": sites})
    del sites["site20"]
    assert len(read_browser({**section(), "sites": sites}).sites) == 20
    assert "must be a table of sites" in refusal({**section(), "sites": []})


@pytest.mark.parametrize(
    "origins",
    [
        [],
        [f"https://s{n}.example" for n in range(21)],
        ["https://a.example", "https://a.example"],
    ],
)
def test_an_origin_list_of_the_wrong_size_or_with_a_repeat_is_refused(
    origins: list[str],
) -> None:
    assert "a list of 1 to 20 different origins" in refusal(with_origins(origins))


@pytest.mark.parametrize(
    "origin",
    [
        "http://docs.example.com",
        "https://docs.example.com:443",
        "https://docs.example.com/",
        "https://docs.example.com/path",
        "https://made-up@docs.example.com",
        "https://Docs.example.com",
        "https://docs.example.com.",
        "https://docs..example.com",
        "https://",
        "https://127.0.0.1",
        "https://2130706433",
        "https://0x7f.1",
        "https://example.0x",
        "https://0x7f.example",
        "https://0x.example",
        "https://shop.0xzz",
        "https://[::1]",
        "https://docs_x.example.com",
        "https://" + "d" * 64 + ".example",
        "https://" + ".".join(["a" * 63] * 4) + ".example",
        1,
    ],
)
def test_an_origin_that_is_not_an_https_host_name_is_refused(origin: Any) -> None:
    assert "must be https:// and a host name" in refusal(with_origins([origin]))


@pytest.mark.parametrize(
    "origin",
    [
        "https://a.example",
        "https://made-up-1.example.co",
        "https://example.1a",
        "https://a0x.example",
        "https://ox7f.example",
        "https://" + "d" * 63 + ".example",
    ],
)
def test_an_https_host_name_is_taken_as_an_origin(origin: str) -> None:
    (site,) = read_browser(with_origins([origin])).sites
    assert site.origins == (origin,)


def test_a_record_leaves_out_where_a_run_happens_and_reads_back() -> None:
    settings = read_browser(section())
    table = browser_table(settings)
    assert not {"docker", "node", "refused_networks"} & set(table)
    assert table["sites"] == {
        "docs": {"origins": ["https://docs.example.com"], "signed_in": False},
        "mail": {
            "origins": ["https://mail.example.com", "https://login.example.com"],
            "signed_in": True,
        },
    }
    behaviour = read_browser_behaviour(table)
    assert (behaviour.docker, behaviour.node, behaviour.refused_networks) == (
        "",
        "",
        (),
    )
    place = read_browser_place(section())
    assert with_place(behaviour, place) == settings


@pytest.mark.parametrize("name", ["docker", "node", "refused_networks"])
def test_a_record_that_says_where_a_run_happens_is_refused(name: str) -> None:
    table = {**browser_table(read_browser(section())), name: section()[name]}
    with pytest.raises(ValueError, match=f"browser.{name} says where a run happens"):
        read_browser_behaviour(table)


def test_the_place_is_read_whatever_the_rest_of_the_draft_says() -> None:
    draft = {**section(), "image": "not an image", "made_up": 1}
    assert read_browser_place(draft) == read_browser_place(section())
    del draft["node"]
    with pytest.raises(ValueError, match="browser.node is missing"):
        read_browser_place(draft)
    with pytest.raises(ValueError, match="browser.docker must be an absolute"):
        read_browser_place({**section(), "docker": "bin/docker"})


def test_a_result_longer_than_any_tools_may_be_is_refused() -> None:
    settings = read_browser(section())
    check_browser_cap(settings, 12_000)
    with pytest.raises(ValueError, match="at most tools.output_cap_chars: 12000"):
        check_browser_cap(settings, 11_999)
