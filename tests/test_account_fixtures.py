"""The Mac app's pictures of the accounts show what the shipped files say.

The app draws an account's sign-in and its tools from the service's
answers, and picks its own words for tools it knows. Its tests read these
fixtures, so a fixture that drifted from the shipped files would let the
app's words drift from what an account can do.
"""

import json
from pathlib import Path

import pytest

from lamplighter.app.connector_file import MappedRow
from lamplighter.app.connector_offers import (
    OFFERS,
    Offer,
    offer_named,
    offered_file,
    set_up_steps,
    sign_in_needs,
)
from lamplighter.app.link.connector_shown import allows_line
from lamplighter.ports.json_value import JsonValue
from tests.test_connector_file import limits

SCREENS = Path(__file__).parent.parent / "mac" / "Fixtures" / "screens"
ACCOUNT_SCREENS = sorted(
    path.name
    for screen in ("Connections", "Connector", "ConnectorReview")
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
            assert shown in [
                as_offered(offer, bool(shown["added"]), known, tmp_path)
                for known in (False, True)
            ]


def as_offered(
    offer: Offer, added: bool, client_known: bool, tmp_path: Path
) -> dict[str, JsonValue]:
    """Give what the service's list says of an account on offer."""
    sign_in = offered_file(offer, limits(tmp_path)).sign_in
    needs = sign_in_needs(sign_in, client_known)
    steps: list[JsonValue] = []
    for step in set_up_steps(offer.service, sign_in, needs):
        said: dict[str, JsonValue] = {"title": step.title}
        if step.say is not None:
            said["say"] = step.say
        if step.page is not None:
            said["page"] = step.page
        steps.append(said)
    return {
        "server": offer.service,
        "title": offer.title,
        "added": added,
        "needs": needs,
        "steps": steps,
    }


@pytest.mark.parametrize("name", ACCOUNT_SCREENS)
def test_an_account_s_tools_are_the_shipped_ones(name: str, tmp_path: Path) -> None:
    for answer in answers(name, "connector.get"):
        connector, tools = answer["connector"], answer["tools"]
        assert isinstance(connector, dict) and isinstance(tools, list)
        offer = offer_named(str(connector["server"]))
        assert offer is not None
        shown: list[dict[str, JsonValue]] = []
        for tool in tools:
            assert isinstance(tool, dict)
            # A made-up new tool stands in the picture of a change.
            if tool["change"] != "new":
                shown.append({key: tool[key] for key in ROW_FIELDS})
        rows = offered_file(offer, limits(tmp_path)).rows
        assert shown == [as_shown(row) for row in rows]


ROW_FIELDS = (
    "name",
    "server_tool",
    "action_class",
    "seen_by_others",
    "can_undo",
    "allows",
)


def as_shown(row: MappedRow) -> dict[str, JsonValue]:
    """Give what the service says of a tool that its server cannot change."""
    return {
        "name": row.model_name,
        "server_tool": row.server_tool,
        "action_class": row.action_class,
        "seen_by_others": row.seen_by_others,
        "can_undo": row.undo is not None,
        "allows": {
            "source": "harness",
            "text": allows_line(row),
            "cut": False,
            "unseen": [],
        },
    }


@pytest.mark.parametrize("offer", OFFERS, ids=lambda offer: offer.service)
def test_every_account_is_pictured_from_its_sign_in_on(offer: Offer) -> None:
    for step in ("SignIn", "Choose"):
        assert f"Connector.{offer.service}{step}.json" in ACCOUNT_SCREENS
