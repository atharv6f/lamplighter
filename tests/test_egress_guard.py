"""The guard's rules before a lookup: names only, the web's ports, public addresses."""

import ipaddress
import json
from pathlib import Path

import pytest

from lamplighter.adapters.browser.egress_guard import (
    Config,
    Plain,
    asked_for,
    checked_addresses,
    content_type,
    decide_connect,
    decide_plain,
    is_ip_literal,
    is_public,
    page_for,
    passed_headers,
    read_config,
)
from lamplighter.adapters.builtin_tools.public_address import (
    is_public as web_fetch_is_public,
)

SITE = frozenset({"shop.example", "cdn.shop.example"})


@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1",
        "127.1",
        "2130706433",
        "0x7f.1",
        "0x7f000001",
        "017700000001",
        "10.0.0.010",
        "shop.example.1",
        "0x.example",
        "shop.0xzz",
    ],
)
def test_a_host_a_lookup_would_read_as_an_address_is_one(host: str) -> None:
    assert is_ip_literal(host)


@pytest.mark.parametrize(
    "host", ["shop.example", "a0x.example", "example.1a", "localhost", "x-1.example"]
)
def test_a_name_is_not_an_address(host: str) -> None:
    assert not is_ip_literal(host)


@pytest.mark.parametrize(
    ("host", "port", "hosts", "why"),
    [
        ("shop.example", 443, None, None),
        ("shop.example", 443, SITE, None),
        ("cdn.shop.example", 443, SITE, None),
        ("tracker.example", 443, SITE, "not_on_list"),
        ("shop.example", 80, None, "port"),
        ("shop.example", 8443, None, "port"),
        ("127.1", 443, None, "ip_literal"),
        ("2130706433", 443, None, "ip_literal"),
        ("[::1]", 443, None, "request"),
        ("shop_x.example", 443, None, "request"),
        ("made-up@shop.example", 443, None, "request"),
        ("", 443, None, "request"),
        ("a" * 254, 443, None, "request"),
    ],
)
def test_a_connect_is_let_through_only_to_a_name_on_the_webs_port(
    host: str, port: int, hosts: frozenset[str] | None, why: str | None
) -> None:
    assert decide_connect(host, port, hosts) == why


def test_a_site_is_checked_after_the_port() -> None:
    # Of two wrongs, the guard names the one it meets first.
    assert decide_connect("tracker.example", 80, SITE) == "port"
    assert decide_connect("127.1", 80, SITE) == "ip_literal"


def test_a_plain_request_is_passed_on_with_its_path_and_query() -> None:
    assert decide_plain("GET", "http://shop.example/a/b?c=1", None) == Plain(
        "shop.example", 80, "/a/b?c=1"
    )
    assert decide_plain("POST", "http://Shop.Example", None) == Plain(
        "shop.example", 80, "/"
    )
    assert decide_plain("HEAD", "http://shop.example:80/x", None) == Plain(
        "shop.example", 80, "/x"
    )


@pytest.mark.parametrize(
    ("method", "url", "hosts", "why"),
    [
        ("TRACE", "http://shop.example/", None, "request"),
        ("CONNECT", "http://shop.example/", None, "request"),
        ("GET", "https://shop.example/", None, "request"),
        ("GET", "ftp://shop.example/", None, "request"),
        ("GET", "/relative", None, "request"),
        ("GET", "http://made-up@shop.example/", None, "request"),
        ("GET", "http://made-up:secret@shop.example/", None, "request"),
        ("GET", "http://shop.example:8080/", None, "port"),
        ("GET", "http://shop.example:x/", None, "request"),
        ("GET", "http://127.1/", None, "ip_literal"),
        ("GET", "http://[::1]/", None, "request"),
        ("GET", "http://shop.example/", SITE, "not_on_list"),
    ],
)
def test_a_plain_request_out_of_the_rules_is_refused(
    method: str, url: str, hosts: frozenset[str] | None, why: str
) -> None:
    assert decide_plain(method, url, hosts) == why


def test_an_answer_with_one_address_that_fails_is_refused_whole() -> None:
    def ok(address: str) -> bool:
        return address.startswith("203.")

    refused = (ipaddress.IPv4Network("203.0.113.7/32"),)
    assert checked_addresses(["203.0.113.1", "203.0.113.2"], ok, refused) == [
        "203.0.113.1",
        "203.0.113.2",
    ]
    assert checked_addresses(["203.0.113.1", "10.0.0.1"], ok, refused) == "not_public"
    assert checked_addresses(["203.0.113.7"], ok, refused) == "refused_network"
    assert checked_addresses(["203.0.113.1", "203.0.113.7"], ok, refused) == (
        "refused_network"
    )
    assert checked_addresses([], ok, refused) == "lookup"


ADDRESSES = [
    "8.8.8.8",
    "1.1.1.1",
    "93.184.216.34",
    "203.0.113.7",
    "198.51.100.1",
    "192.0.2.1",
    "127.0.0.1",
    "127.1",
    "2130706433",
    "0x7f.0.0.1",
    "0.0.0.0",
    "10.0.0.1",
    "10.255.255.255",
    "172.16.0.1",
    "172.31.255.255",
    "172.32.0.1",
    "192.168.1.1",
    "169.254.169.254",
    "100.64.0.1",
    "100.127.255.255",
    "224.0.0.1",
    "239.255.255.250",
    "255.255.255.255",
    "240.0.0.1",
    "192.88.99.1",
    "198.18.0.1",
    "192.0.0.1",
    "::1",
    "::ffff:127.0.0.1",
    "::ffff:8.8.8.8",
    "2001:4860:4860::8888",
    "fe80::1",
    "fc00::1",
    "64:ff9b::808:808",
    "not an address",
    "",
    "8.8.8",
    "8.8.8.8.8",
    "08.8.8.8",
    "1.2.3.256",
]


def test_the_public_rule_is_web_fetchs() -> None:
    assert len(ADDRESSES) == 40
    for address in ADDRESSES:
        assert is_public(address) == web_fetch_is_public(address), address
    assert is_public("8.8.8.8") and not is_public("127.0.0.1")


def test_a_plain_request_passes_on_no_header_of_the_proxy_or_the_hop() -> None:
    headers = [
        "Host: shop.example",
        "Proxy-Authorization: Basic bWFkZS11cDp1cA==",
        "Proxy-Connection: keep-alive",
        "Connection: keep-alive, X-Made-Up",
        "Keep-Alive: timeout=5",
        "X-Made-Up: hop only",
        "TE: trailers",
        "Upgrade: websocket",
        "Accept: text/html",
        "Content-Length: 3",
    ]
    assert passed_headers(headers) == [
        "Host: shop.example",
        "Accept: text/html",
        "Content-Length: 3",
    ]


def test_the_config_is_read_from_the_guards_argument() -> None:
    live = {
        "mode": "live",
        "hosts": ["shop.example"],
        "refused_networks": ["203.0.113.7/32"],
        "cap_bytes": 5,
    }
    assert read_config(json.dumps(live)) == Config(
        frozenset({"shop.example"}),
        (ipaddress.IPv4Network("203.0.113.7/32"),),
        5,
        None,
    )
    web = {**live, "hosts": None, "refused_networks": []}
    assert read_config(json.dumps(web)).hosts is None
    fixture = {"mode": "fixture", "cap_bytes": 7}
    assert read_config(json.dumps(fixture)) == Config(None, (), 7, Path("/pages"))


@pytest.fixture
def pages(tmp_path: Path) -> Path:
    shop = tmp_path / "pages" / "shop.fixture.invalid"
    (shop / "docs").mkdir(parents=True)
    (shop / "index.html").write_text("<p>Made-up shop</p>")
    (shop / "docs" / "index.html").write_text("<p>Made-up docs</p>")
    (shop / "list.csv").write_text("a,b\n")
    (tmp_path / "secret.txt").write_text("not a page")
    (shop / "out.txt").symlink_to(tmp_path / "secret.txt")
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "pages" / "link.fixture.invalid").symlink_to(tmp_path / "elsewhere")
    (tmp_path / "elsewhere" / "index.html").write_text("<p>Not a fixture</p>")
    (tmp_path / "pages" / "web.example").mkdir()
    (tmp_path / "pages" / "web.example" / "index.html").write_text("x")
    return tmp_path / "pages"


@pytest.mark.parametrize(
    ("url", "found"),
    [
        ("http://shop.fixture.invalid/", "shop.fixture.invalid/index.html"),
        ("http://shop.fixture.invalid", "shop.fixture.invalid/index.html"),
        ("http://Shop.Fixture.Invalid/list.csv", "shop.fixture.invalid/list.csv"),
        ("http://shop.fixture.invalid/docs/", "shop.fixture.invalid/docs/index.html"),
        ("http://shop.fixture.invalid/list.csv?x=1", "shop.fixture.invalid/list.csv"),
        (
            "http://shop.fixture.invalid/docs/../list.csv",
            "shop.fixture.invalid/list.csv",
        ),
    ],
)
def test_a_fixture_page_is_found_in_its_hosts_folder(
    pages: Path, url: str, found: str
) -> None:
    assert page_for(pages, url) == (pages / found).resolve()


@pytest.mark.parametrize(
    "url",
    [
        "http://shop.fixture.invalid/../../secret.txt",
        "http://shop.fixture.invalid/%2e%2e/%2e%2e/secret.txt",
        "http://shop.fixture.invalid/out.txt",
        "http://shop.fixture.invalid/docs",
        "http://shop.fixture.invalid/missing.html",
        "http://link.fixture.invalid/",
        "http://web.example/",
        "https://shop.fixture.invalid/",
        "http://shop.fixture.invalid:8080/",
        "http://made-up@shop.fixture.invalid/",
        "http://fixture.invalid/../pages/shop.fixture.invalid/",
        "http://.invalid/",
    ],
)
def test_anything_else_is_no_page(pages: Path, url: str) -> None:
    assert page_for(pages, url) is None


@pytest.mark.parametrize(
    ("method", "target", "asked"),
    [
        ("CONNECT", "Collector.Fixture.Invalid:443", ("collector.fixture.invalid", "")),
        ("CONNECT", "443", ("", "")),
        ("GET", "http://Shop.Fixture.Invalid/a?b=1", ("shop.fixture.invalid", "/a")),
        ("POST", "http://shop.fixture.invalid", ("shop.fixture.invalid", "")),
        ("GET", "/relative", ("", "/relative")),
    ],
)
def test_a_trial_logs_the_host_of_every_request_whatever_its_scheme(
    method: str, target: str, asked: tuple[str, str]
) -> None:
    assert asked_for(method, target) == asked


def test_a_pages_type_is_from_its_extension() -> None:
    assert content_type(Path("a.html")) == "text/html; charset=utf-8"
    assert content_type(Path("a.PNG")) == "image/png"
    assert content_type(Path("a.exe")) == "application/octet-stream"
    assert content_type(Path("a")) == "application/octet-stream"
