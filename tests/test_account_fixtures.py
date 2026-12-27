"""The Mac app's pictures of the accounts show what the shipped files say.

The app draws an account's sign-in and its tools from the service's
answers, and picks its own words for tools it knows. Its tests read these
fixtures, so a fixture that drifted from the shipped files would let the
app's words drift from what an account can do.
"""

import json
from pathlib import Path

import pytest

from lamplighter.app.connector_file import MappedRow, MappingFile, read_mapping
from lamplighter.app.connector_offers import (
    OFFERS,
    Offer,
    offer_named,
    offered_bytes,
    offered_file,
    set_up_steps,
    sign_in_needs,
)
from lamplighter.app.link.connector_shown import allows_line, may_allow
from lamplighter.core.accounts import account_alone
from lamplighter.ports import SignIn
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_records import SignInNeeds
from tests.test_connector_file import limits

SCREENS = Path(__file__).parent.parent / "mac" / "Fixtures" / "screens"
ACCOUNT_SCREENS = sorted(
    path.name
    for screen in ("Connections", "AddAccount", "Connector", "ConnectorReview")
    for path in [SCREENS / f"{screen}.json", *SCREENS.glob(f"{screen}.*.json")]
)


def answers(name: str, method: str) -> list[dict[str, JsonValue]]:
    """Give the results a fixture's service gives to a read."""
    fixture = json.loads((SCREENS / name).read_text())
    return [
        read["answer"]["result"]
        for read in fixture["reads"]
        if read["method"] == method and "result" in read["answer"]
    ]


@pytest.mark.parametrize("name", ACCOUNT_SCREENS)
def test_the_accounts_on_offer_are_the_shipped_ones(name: str, tmp_path: Path) -> None:
    for answer in answers(name, "connector.list"):
        offered = answer["offered"]
        assert isinstance(offered, list)
        assert len(offered) == len(OFFERS)
        for offer, shown in zip(OFFERS, offered, strict=True):
            assert isinstance(shown, dict)
            # Whose keys there are goes by the accounts of the picture.
            assert {**shown, "keys_of": []} == as_offered(offer, tmp_path)


def as_offered(offer: Offer, tmp_path: Path) -> dict[str, JsonValue]:
    """Give what the service's list says of an app on offer."""
    sign_in = offered_file(offer, limits(tmp_path)).sign_in
    needs = sign_in_needs(sign_in, client_known=False)
    return {
        "service": offer.service,
        "title": offer.title,
        "keys_of": [],
        "needs": needs,
        "steps": as_steps(offer, sign_in, needs),
        "again": as_steps(offer, sign_in, sign_in_needs(sign_in, client_known=True)),
    }


def as_steps(offer: Offer, sign_in: SignIn, needs: SignInNeeds) -> list[JsonValue]:
    """Give the owner's steps as the service's list writes them."""
    steps: list[JsonValue] = []
    for step in set_up_steps(offer.service, sign_in, needs):
        said: dict[str, JsonValue] = {"title": step.title}
        if step.say is not None:
            said["say"] = step.say
        if step.page is not None:
            said["page"] = step.page
        steps.append(said)
    return steps


@pytest.mark.parametrize("name", ACCOUNT_SCREENS)
def test_an_account_s_tools_are_the_shipped_ones(name: str, tmp_path: Path) -> None:
    for answer in answers(name, "connector.get"):
        connector, tools = answer["connector"], answer["tools"]
        assert isinstance(connector, dict) and isinstance(tools, list)
        offer = offer_named(str(connector["service"]))
        assert offer is not None
        shown: list[dict[str, JsonValue]] = []
        for tool in tools:
            assert isinstance(tool, dict)
            # A made-up new tool stands in the picture of a change.
            if tool["change"] != "new":
                shown.append({key: tool[key] for key in ROW_FIELDS})
        server = str(connector["server"])
        read = read_mapping(server, offered_bytes(offer), limits(tmp_path))
        assert isinstance(read, MappingFile)
        assert shown == [as_shown(row, server) for row in read.rows]


ROW_FIELDS = (
    "name",
    "server_tool",
    "action_class",
    "seen_by_others",
    "can_undo",
    "may_allow",
    "allows",
)


def as_shown(row: MappedRow, server: str) -> dict[str, JsonValue]:
    """Give what the service says of a tool that its server cannot change."""
    return {
        "name": row.model_name,
        "server_tool": row.server_tool,
        "action_class": row.action_class,
        "seen_by_others": row.seen_by_others,
        "can_undo": row.undo is not None,
        "may_allow": may_allow(row, account_alone(server)),
        "allows": {
            "source": "harness",
            "text": allows_line(row),
            "cut": False,
            "unseen": [],
        },
    }


@pytest.mark.parametrize("offer", OFFERS, ids=lambda offer: offer.service)
def test_every_account_is_pictured_from_its_sign_in_on(offer: Offer) -> None:
    assert f"AddAccount.{offer.service}.json" in ACCOUNT_SCREENS
    assert f"Connector.{offer.service}Choose.json" in ACCOUNT_SCREENS
