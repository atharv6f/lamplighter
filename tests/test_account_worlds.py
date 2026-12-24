"""The made-up accounts, through the real client: each kind of answer comes through."""

import asyncio
from datetime import UTC, datetime

import pytest

from lamplighter.ports import JsonObject, ToolResult
from tests.live.connected_worlds import ConnectedWorlds

NOW = datetime(2026, 5, 4, 12, tzinfo=UTC)
ORCHARD: JsonObject = {"owner": "orchard-works", "repo": "harvester"}


def asked(name: str, arguments: JsonObject) -> ToolResult:
    async def ask() -> object:
        connected = ConnectedWorlds(None, NOW)
        try:
            return await connected.tools.call(name, arguments)
        finally:
            await connected.close()

    got = asyncio.run(ask())
    assert isinstance(got, ToolResult), got
    return got


@pytest.mark.parametrize(
    ("name", "arguments", "holds"),
    [
        ("github__list_pull_requests", ORCHARD, "ladder height"),
        ("github__list_branches", ORCHARD, "ladder-rows"),
        ("github__list_commits", ORCHARD, "new crates"),
        ("github__get_file_contents", {**ORCHARD, "path": "README.md"}, "ripeness"),
        ("github__search_pull_requests", {"query": "is:open author:@me"}, "sprayed"),
        ("calendar__list_events", {}, "Dentist"),
        ("notion__search", {"query": "greenhouse"}, "Greenhouse"),
        ("notion__fetch", {"id": "a11ce"}, "Lindqvist"),
        ("slack__search", {"query": "clutch in:#ops-van"}, "garage"),
        ("gmail__search_threads", {"query": "kiln shelves"}, "Ember"),
        ("gmail__search_threads", {"query": "in:inbox"}, "Priya"),
        ("gmail__search_threads", {"query": "roof OR boat"}, "Priya"),
        ("gmail__get_thread", {"threadId": "18c1"}, "KS-20918"),
    ],
)
def test_a_right_call_gives_what_is_there(
    name: str, arguments: JsonObject, holds: str
) -> None:
    got = asked(name, arguments)
    assert not got.is_error
    assert holds in got.text


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("github__list_pull_requests", {"owner": "sam-example", "repo": "harvester"}),
        ("github__search_pull_requests", {"query": "repo:sam-example/harvester"}),
        ("calendar__list_events", {"calendarId": "Rowing club"}),
        ("notion__fetch", {"id": "tax-2026"}),
        ("slack__read_channel", {"channel_id": "leadership"}),
        ("gmail__get_thread", {"threadId": "nothing"}),
    ],
)
def test_a_wrong_name_is_refused_as_the_service_would(
    name: str, arguments: JsonObject
) -> None:
    assert asked(name, arguments).is_error


def test_a_calendar_that_was_not_named_is_not_looked_in() -> None:
    assert "Rowing" not in asked("calendar__list_events", {}).text
