"""The accounts on offer: a page opened filled in asks for what the file asks for."""

import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from lamplighter.app.connector_offers import (
    FILES,
    OFFERS,
    offer_named,
    offered_bytes,
    offered_file,
    set_up_steps,
    sign_in_needs,
)
from lamplighter.ports import OAuthSignIn
from tests.test_connector_file import limits


def test_each_shipped_file_is_offered_once() -> None:
    named = [offer.service for offer in OFFERS]
    assert sorted(named) == sorted(path.stem for path in FILES.glob("*.toml"))
    gmail = offer_named("gmail")
    assert gmail is not None and gmail.title == "Gmail"
    assert offered_bytes(gmail) == (FILES / "gmail.toml").read_bytes()
    assert offer_named("notes") is None


def pages(server: str, tmp_path: Path) -> list[str]:
    offer = offer_named(server)
    assert offer is not None
    sign_in = offered_file(offer, limits(tmp_path)).sign_in
    steps = set_up_steps(server, sign_in, sign_in_needs(sign_in, client_known=False))
    return [step.page for step in steps if step.page is not None]


def test_slack_s_page_makes_the_app_the_file_signs_in_with(tmp_path: Path) -> None:
    [page] = pages("slack", tmp_path)
    asked = parse_qs(urlsplit(page).query)
    assert page.startswith("https://api.slack.com/apps?")
    assert asked["new_app"] == ["1"]
    manifest = json.loads(asked["manifest_json"][0])
    offer = offer_named("slack")
    assert offer is not None
    sign_in = offered_file(offer, limits(tmp_path)).sign_in
    assert isinstance(sign_in, OAuthSignIn)
    assert manifest["oauth_config"] == {
        "redirect_urls": ["http://localhost:53118/callback"],
        "scopes": {"user": list(sign_in.scopes)},
        "pkce_enabled": True,
    }
    assert manifest["settings"] == {"is_mcp_enabled": True}


def test_github_s_page_asks_for_what_the_rows_do(tmp_path: Path) -> None:
    [page] = pages("github", tmp_path)
    asked = {key: each for key, [each] in parse_qs(urlsplit(page).query).items()}
    assert page.startswith("https://github.com/settings/personal-access-tokens/new?")
    del asked["description"]
    assert asked == {
        "name": "Lamplighter",
        "expires_in": "90",
        "contents": "write",
        "pull_requests": "write",
        "issues": "read",
        "metadata": "read",
    }


@pytest.mark.parametrize("server", ["gmail", "calendar"])
def test_google_s_page_makes_a_client_for_an_app_on_this_mac(
    server: str, tmp_path: Path
) -> None:
    [page] = pages(server, tmp_path)
    assert page == (
        "https://console.cloud.google.com/auth/overview/personal"
        "?apis=ws%2Cwsmcp&clientType=desktop&isAgent=true"
    )


def test_notion_opens_no_page(tmp_path: Path) -> None:
    assert pages("notion", tmp_path) == []


@pytest.mark.parametrize("server", [offer.service for offer in OFFERS])
@pytest.mark.parametrize("client_known", [False, True])
def test_the_steps_end_with_the_sign_in_after_what_it_needs(
    server: str, client_known: bool, tmp_path: Path
) -> None:
    offer = offer_named(server)
    assert offer is not None
    sign_in = offered_file(offer, limits(tmp_path)).sign_in
    needs = sign_in_needs(sign_in, client_known)
    steps = set_up_steps(server, sign_in, needs)
    assert steps[-1].title in ("Sign in", "Connect")
    # First a page to make it on, then where you give it, then the sign-in.
    pages = [step.page is not None for step in steps]
    assert pages == ([False] if needs == "nothing" else [True, False, False])
