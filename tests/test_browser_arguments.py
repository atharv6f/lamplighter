"""The browser's own checks of arguments, which never raise, and its targets."""

import pytest

from lamplighter.adapters.browser.arguments import outside_site, problem, target
from lamplighter.adapters.browser.entries import open_reader, signed_in_reader
from lamplighter.adapters.browser.settings import Site
from lamplighter.core.arguments_check import unsupported
from lamplighter.ports import JsonObject, JsonValue
from tests.test_browser_run_lines import SETTINGS

SITE = Site("shop", ("https://shop.example", "https://cdn.shop.example"), True)
FIELD: JsonObject = {"ref": "e13", "field": "Note", "text": "made-up"}


def press(**changed: JsonValue) -> JsonObject:
    given: JsonObject = {
        "ref": "e5",
        "element": "Buy",
        "within": "",
        "page": "https://shop.example/",
        "fields": [FIELD],
    }
    return {**given, **changed}


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("browser_open", {"url": "https://shop.example/a?b=c#d"}),
        ("browser_open", {"url": "http://shop.example:8080/"}),
        ("browser_follow", {"ref": "f1e12"}),
        ("browser_back", {}),
        ("browser_look", {}),
        ("browser_look", {"part": 100}),
        ("browser_find", {"text": "desk\tlamp"}),
        ("browser_type", {**FIELD, "text": ""}),
        ("browser_press", press()),
        ("browser_press", press(fields=[], within="Desk lamp")),
    ],
)
def test_arguments_within_the_limits_pass(name: str, arguments: JsonObject) -> None:
    assert problem(name, arguments, signed_in=False) is None


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("browser_open", {"url": ""}),
        ("browser_open", {"url": "https://shop.example/" + "a" * 2_048}),
        ("browser_open", {"url": "ftp://shop.example/"}),
        ("browser_open", {"url": "https://who@shop.example/"}),
        ("browser_open", {"url": "https:///no-host"}),
        ("browser_open", {"url": "https://shop.example:99999/"}),
        ("browser_open", {"url": "https://[made-up/"}),
        ("browser_open", {"url": "https://shop.example/a b"}),
        ("browser_open", {"url": 7}),
        ("browser_open", {"url": "https://shop.example/", "extra": 1}),
        ("browser_follow", {"ref": "e" * 17}),
        ("browser_follow", {"ref": ""}),
        ("browser_back", {"ref": "e1"}),
        ("browser_look", {"part": 101}),
        ("browser_look", {"part": 1.5}),
        ("browser_find", {"text": ""}),
        ("browser_find", {"text": "x" * 201}),
        ("browser_type", {**FIELD, "text": "x" * 501}),
        ("browser_type", {**FIELD, "field": ""}),
        ("browser_type", {**FIELD, "text": "line\nbreak"}),
        ("browser_type", {**FIELD, "page": "https://shop.example/"}),
        ("browser_press", press(element="")),
        ("browser_press", press(within="w" * 201)),
        ("browser_press", press(fields=[FIELD] * 6)),
        ("browser_press", press(fields=[{"ref": "e13", "field": "Note"}])),
        ("browser_press", press(fields=[{**FIELD, "more": "x"}])),
        ("browser_press", press(fields=["e13"])),
        ("browser_press", press(fields={"ref": "e13"})),
        ("browser_press", press(fields=[{**FIELD, "ref": "e-13"}])),
    ],
)
def test_arguments_past_a_limit_are_said_in_words(
    name: str, arguments: JsonObject
) -> None:
    said = problem(name, arguments, signed_in=False)
    assert said is not None and said.endswith(".")


def test_a_signed_in_typing_names_its_page() -> None:
    typing = {**FIELD, "page": "https://shop.example/"}
    assert problem("browser_type", typing, signed_in=True) is None
    assert problem("browser_type", FIELD, signed_in=True) is not None


@pytest.mark.parametrize(
    "url",
    [
        "https://shop.example/",
        "https://cdn.shop.example/a.css",
        "https://shop.example:443/x",
        "https://SHOP.example/",
    ],
)
def test_an_address_of_the_site_may_be_opened(url: str) -> None:
    assert outside_site(url, SITE) is None


@pytest.mark.parametrize(
    "url",
    [
        "http://shop.example/",
        "https://shop.example:8443/",
        "https://other.example/",
        "https://shop.example.other.example/",
        "https://evil-shop.example/",
    ],
)
def test_an_address_outside_the_site_is_refused(url: str) -> None:
    assert outside_site(url, SITE) == (
        "This reader may open only the addresses of shop:"
        " https://shop.example, https://cdn.shop.example."
    )


def test_a_target_never_raises_and_is_fixed_for_a_bad_argument() -> None:
    for name in ("browser_open", "browser_follow", "browser_type", "browser_press"):
        assert target(name, {}) == "browser"
        assert target(name, {"url": None, "ref": [1], "page": {"a": 1}}) == "browser"


def test_every_schema_uses_only_what_the_core_checks() -> None:
    entries = (*open_reader(SETTINGS, None), *signed_in_reader(SETTINGS, SITE))
    for entry in entries:
        assert unsupported(entry.spec.arguments_schema) == (), entry.spec.name
