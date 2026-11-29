"""A reader's site: offered as a choice of the app's sites, and carried to its tools."""

import asyncio
import dataclasses

from lamplighter.core import TurnEnd
from lamplighter.core.harness_texts import (
    READ_PAGES_DESCRIPTION,
    READ_PAGES_SITES_DESCRIPTION,
)
from lamplighter.core.sub_run_kinds import sub_run_entries
from tests.run_history import SESSION
from tests.sub_run_kit import (
    ANSWER,
    PARENT_SPEC,
    TASK,
    Children,
    ask,
    deps_with,
    of_type,
    parent_loop,
    reads,
    says,
    turn,
)

SITES_SPEC = dataclasses.replace(PARENT_SPEC, site_names=("shop", "bank"))


def test_a_reader_with_no_sites_takes_only_a_task() -> None:
    (entry,) = sub_run_entries(("read_pages",), 20_000, ())
    assert entry.spec.description == READ_PAGES_DESCRIPTION
    properties = entry.spec.arguments_schema["properties"]
    assert isinstance(properties, dict) and list(properties) == ["task"]


def test_a_reader_with_sites_may_name_one_of_them() -> None:
    (entry,) = sub_run_entries(("read_pages",), 20_000, ("shop", "bank"))
    assert entry.spec.description == READ_PAGES_SITES_DESCRIPTION
    schema = entry.spec.arguments_schema
    properties = schema["properties"]
    assert isinstance(properties, dict) and list(properties) == ["task", "site"]
    site = properties["site"]
    assert isinstance(site, dict) and site["enum"] == ["bank", "shop"]
    # The site may be left out, for an open reader.
    assert schema["required"] == ["task"]
    assert schema["additionalProperties"] is False


def test_the_named_site_reaches_the_brief_and_the_childs_tools() -> None:
    asyncio.run(_the_named_site_reaches_the_brief_and_the_childs_tools())


async def _the_named_site_reaches_the_brief_and_the_childs_tools() -> None:
    parent = (reads("read_pages", {"task": TASK, "site": "shop"}), says(ANSWER))
    loop = parent_loop(parent)
    children = Children()
    await ask(loop)
    ended = await turn(deps_with(loop, children), SITES_SPEC)
    assert isinstance(ended, TurnEnd) and ended.reason == "done"
    events = await loop.events(SESSION)
    (intent,) = [e for e in of_type(events, "tool_intent") if "sub_run" in e.payload]
    saved = intent.payload["sub_run"]
    assert isinstance(saved, dict) and saved["settings"] == {"site": "shop"}
    assert [start.settings for start in children.opened] == [{"site": "shop"}]


def test_a_site_that_is_not_offered_starts_no_reader() -> None:
    asyncio.run(_a_site_that_is_not_offered_starts_no_reader())


async def _a_site_that_is_not_offered_starts_no_reader() -> None:
    parent = (reads("read_pages", {"task": TASK, "site": "mail"}), says(ANSWER))
    loop = parent_loop(parent)
    children = Children()
    await ask(loop)
    ended = await turn(deps_with(loop, children), SITES_SPEC)
    assert isinstance(ended, TurnEnd) and ended.reason == "done"
    events = await loop.events(SESSION)
    (result,) = of_type(events, "tool_result")
    assert result.payload["is_error"] is True
    assert not [e for e in of_type(events, "tool_intent") if "sub_run" in e.payload]
    assert children.opened == []


def test_a_site_with_no_sites_offered_starts_no_reader() -> None:
    asyncio.run(_a_site_with_no_sites_offered_starts_no_reader())


async def _a_site_with_no_sites_offered_starts_no_reader() -> None:
    parent = (reads("read_pages", {"task": TASK, "site": "shop"}), says(ANSWER))
    loop = parent_loop(parent)
    children = Children()
    await ask(loop)
    ended = await turn(deps_with(loop, children))
    assert isinstance(ended, TurnEnd) and ended.reason == "done"
    (result,) = of_type(await loop.events(SESSION), "tool_result")
    assert result.payload["is_error"] is True
    assert children.opened == []
