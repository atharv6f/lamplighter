"""The card that asks for your yes names tools as the account's page does."""

import re
from dataclasses import replace
from pathlib import Path

import pytest

from lamplighter.app.connector_offers import OFFERS
from lamplighter.app.link.tool_titles import TOOL_TITLES, TitledTool, plain_names
from lamplighter.core import Account
from lamplighter.ports.owner_records import ActionClass, ConnectorTool, MarkedText

TABLE = (
    Path(__file__).parent.parent
    / "mac/Sources/Core/Features/Connections/AccountTable.swift"
)
GMAIL = Account("gmail2", "gmail", "Gmail", "Work", None)
CLASSES: dict[str, ActionClass] = {
    "compensable": "compensable",
    "irreversible": "irreversible",
    "externalMessage": "external_message",
}


def tool(titled: TitledTool) -> ConnectorTool:
    """Make the record of a tool that is as its title takes it to be."""
    return ConnectorTool(
        name=f"gmail2__{titled.name}",
        server_tool=titled.name,
        action_class=titled.action_class,
        seen_by_others=titled.seen_by_others,
        can_undo=titled.can_undo,
        answer="ask",
        may_allow=True,
        change="new",
        description=MarkedText(
            text="Made-up words.", source="outside", unseen=(), cut=False
        ),
    )


def gmail(*titles: str) -> list[ConnectorTool]:
    """Make the tools that Gmail's titles stand for."""
    return [
        tool(each)
        for title in TOOL_TITLES["gmail"]
        if title.title in titles
        for each in title.tools
    ]


def swift_titles(service: str) -> list[tuple[str, tuple[TitledTool, ...]]]:
    """Read the titles of an app, and their tools, from the app's own table."""
    text = TABLE.read_text()
    entry = text.split(f'service: "{service}"')[1].split("private let ")[0]
    found: list[tuple[str, tuple[TitledTool, ...]]] = []
    for group in entry.split("ToolGroup(")[1:]:
        title = re.search(r'title: "([^"]+)"', group)
        assert title is not None
        tools = tuple(
            TitledTool(read)
            if read
            else TitledTool(
                name,
                CLASSES[kind],
                "seenByOthers: true" in rest,
                "canUndo: true" in rest,
            )
            for read, name, kind, rest in re.findall(
                r'\.read\("(\w+)"\)'
                r'|KnownTool\(\s*name: "(\w+)", actionClass: \.(\w+)([^)]*)\)',
                group,
            )
        )
        found.append((title[1], tools))
    return found


@pytest.mark.parametrize("service", [offer.service for offer in OFFERS])
def test_the_titles_are_those_of_the_app(service: str) -> None:
    assert [(each.title, each.tools) for each in TOOL_TITLES[service]] == swift_titles(
        service
    )


def test_tools_that_do_one_thing_are_named_once_by_what_they_do() -> None:
    tools = gmail("Read your email", "Write drafts", "Send email")
    assert plain_names(GMAIL, tools) == [
        ("read your email", False),
        ("write drafts", False),
        ("send email", True),
    ]


def test_some_of_the_tools_behind_a_title_go_by_their_own_names() -> None:
    assert plain_names(GMAIL, gmail("Read your email")[:2]) == [
        ("search threads", False),
        ("get thread", False),
    ]


@pytest.mark.parametrize(
    "other",
    [
        {"action_class": "irreversible"},
        {"seen_by_others": True},
        {"can_undo": False},
    ],
)
def test_a_tool_that_is_not_as_its_title_says_goes_by_its_own_name(
    other: dict[str, object],
) -> None:
    (draft,) = gmail("Write drafts")
    changed = replace(draft, **other)  # pyright: ignore[reportArgumentType]
    assert plain_names(GMAIL, [changed]) == [("create draft", changed.seen_by_others)]


def test_a_server_of_your_own_has_no_titles() -> None:
    own = replace(GMAIL, service="files")
    assert plain_names(own, gmail("Star messages")) == [("star", False)]
