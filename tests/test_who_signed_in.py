"""Who signed in is read from each service's own answer, and saved with the sign-in."""

import base64
import json
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.broker import who
from lamplighter.adapters.broker.item import OAuthItem, StaticItem, decoded, encoded
from lamplighter.adapters.broker.who import who_in
from lamplighter.app.connector_file import MappingFile, mapping_path, read_mapping
from lamplighter.app.connector_offers import FILES, OFFERS
from lamplighter.ports import Failure, OAuthSignIn, Secret, SignedInAs, signed_in_as
from tests.broker_world import SIGN_IN, oauth_item, static_item
from tests.test_broker_sign_in import ISSUER, Run
from tests.test_connector_file import limits

CLIENT = "made-up-client"
JO: dict[str, Any] = {
    "iss": "https://accounts.google.com",
    "aud": CLIENT,
    "sub": "1010",
    "email": "jo@larkspur.example",
}
GOOGLE = replace(SIGN_IN, issuer="https://accounts.google.com")
SLACK = replace(SIGN_IN, issuer="https://mcp.slack.com")
NOTION = replace(SIGN_IN, issuer="https://mcp.notion.com")


def id_token(claims: Mapping[str, Any]) -> str:
    """Make up an ID token. Its signature is no signature."""
    middle = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=")
    return f"e30.{middle.decode()}.c2ln"


def test_google_s_token_gives_the_fixed_key_and_the_address() -> None:
    assert who_in(GOOGLE, {"id_token": id_token(JO)}, CLIENT) == SignedInAs(
        "1010", "jo@larkspur.example", company=False
    )
    work = {**JO, "hd": "halyard.example", "email": "jo@halyard.example"}
    found = who_in(GOOGLE, {"id_token": id_token(work)}, CLIENT)
    assert found is not None and found.company


@pytest.mark.parametrize(
    "answer",
    [
        {},
        {"id_token": 7},
        {"id_token": "one.two"},
        {"id_token": "a.!!!.c"},
        {"id_token": "a.\u00e9.c"},
        {"id_token": id_token({**JO, "iss": "https://elsewhere.invalid"})},
        {"id_token": id_token({**JO, "aud": "another-client"})},
        {"id_token": id_token({**JO, "sub": ""})},
        {"id_token": id_token({key: JO[key] for key in ("iss", "aud", "sub")})},
        ["a list"],
    ],
)
def test_a_google_answer_that_is_not_for_this_client_names_nobody(answer: Any) -> None:
    assert who_in(GOOGLE, answer, CLIENT) is None


def test_slack_and_notion_name_the_workspace_and_the_person() -> None:
    slack = {"user_id": "U1", "team": {"id": "T1", "name": "Halyard"}}
    assert who_in(SLACK, slack, CLIENT) == SignedInAs("T1/U1", "Halyard", company=True)
    assert who_in(SLACK, {"team": {"id": "T1"}}, CLIENT) is None
    assert who_in(SLACK, {"user_id": "U1"}, CLIENT) is None
    notion = {"user_id": "u1", "workspace_id": "w1", "workspace_name": "Jo's"}
    assert who_in(NOTION, notion, CLIENT) == SignedInAs("w1/u1", "Jo's", company=False)
    assert who_in(NOTION, {"user_id": "u1"}, CLIENT) is None


def test_every_shipped_browser_sign_in_has_a_reader(tmp_path: Path) -> None:
    for offer in OFFERS:
        text = (FILES / f"{offer.service}.toml").read_bytes()
        mapping = read_mapping(offer.service, text, limits(tmp_path))
        assert isinstance(mapping, MappingFile)
        if isinstance(mapping.sign_in, OAuthSignIn):
            assert who.tells_who(mapping.sign_in), offer.service
        if offer.service in ("gmail", "calendar"):
            assert isinstance(mapping.sign_in, OAuthSignIn)
            assert mapping.sign_in.scopes[:2] == ("openid", "email")
    assert mapping_path("x", "gmail2").name == "gmail2.toml"


def _telling(monkeypatch: pytest.MonkeyPatch) -> Run:
    # The made-up service tells who signs in, in Slack's words.
    readers: Any = vars(who)["_READERS"]
    monkeypatch.setitem(readers, ISSUER, readers["https://mcp.slack.com"])
    return Run()


def test_a_sign_in_s_item_holds_who_signed_in(monkeypatch: pytest.MonkeyPatch) -> None:
    run = _telling(monkeypatch)
    run.service.exchange |= {"user_id": "U1", "team": {"id": "T1", "name": "Halyard"}}
    item = run.run()
    assert isinstance(item, OAuthItem)
    assert item.who == SignedInAs("T1/U1", "Halyard", company=True)


def test_a_service_that_should_say_who_and_does_not_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    found = _telling(monkeypatch).run()
    assert isinstance(found, Failure)
    assert found.message == (
        "notes did not say whose account it is, so nothing was saved."
    )


def test_google_s_long_name_for_the_email_box_counts_as_ticked() -> None:
    run = Run(replace(SIGN_IN, scopes=("openid", "email", "notes.read")))
    long = "https://www.googleapis.com/auth/userinfo.email"
    run.service.exchange["scope"] = f"openid {long} notes.read"
    assert isinstance(run.run(), OAuthItem)
    run.service.exchange["scope"] = "openid notes.read"
    assert isinstance(run.run(), Failure)


@pytest.mark.parametrize("item", [oauth_item(), static_item()], ids=["oauth", "typed"])
def test_who_signed_in_is_kept_in_the_item(item: OAuthItem | StaticItem) -> None:
    held = replace(item, who=SignedInAs("1010", "jo@larkspur.example", company=True))
    value = encoded("notes", held)
    assert isinstance(value, Secret)
    read = decoded("notes", value)
    assert not isinstance(read, str) and read.who == held.who


@pytest.mark.parametrize(
    "plain",
    [
        None,
        [],
        {"key": "1", "shown": "x"},
        {"key": "1", "shown": "x", "company": "no"},
        {"key": "", "shown": "x", "company": False},
        {"key": "1", "shown": 2, "company": False},
        {"key": "1", "shown": "x", "company": False, "more": 1},
    ],
)
def test_only_a_whole_record_of_who_reads(plain: Any) -> None:
    assert signed_in_as(plain) is None
