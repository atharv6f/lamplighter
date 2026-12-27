"""The bench's made-up MCP server, spoken to by the harness's own session client."""

import asyncio
import json
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.mcp_session import McpSession
from lamplighter.adapters.mcp_stdio import StdioTransport
from lamplighter.adapters.mcp_wire import LEGACY, MODERN, SessionFailure

FAKES = Path(__file__).resolve().parent.parent / "bench" / "connectors"
SERVICES = ["calendar", "github", "gmail", "notion", "slack"]
PULL = {"owner": "made-up-owner", "repo": "made-up-repo", "pullNumber": 7}
DATA: dict[str, Any] = {
    "reads": {
        "get_me": {"answer": {"login": "made-up-login"}},
        "pull_request_read": {
            "by": ["pullNumber", "method"],
            "answers": {"7/get": {"title": "Made-up change"}},
        },
    }
}


class Fake:
    """One made-up server, its data and state in a test's own folder."""

    def __init__(self, folder: Path, service: str, revision: str) -> None:
        self.state = folder / "state.json"
        self.state.write_text(json.dumps({"calls": [], "items": {}}))
        data = folder / "data.json"
        data.write_text(json.dumps(DATA))
        self.argv = [
            sys.executable,
            str(FAKES / "fake_server.py"),
            "--service",
            service,
            "--tools",
            str(FAKES / service / "tools.json"),
            "--revision",
            revision,
        ]
        self.env = {"FAKE_DATA": str(data), "FAKE_STATE": str(self.state)}
        self.folder = folder

    async def opened(self) -> McpSession:
        started = await StdioTransport.start(self.argv, self.env, str(self.folder))
        assert isinstance(started, StdioTransport), started
        session = McpSession(started, "made-up", "0")
        assert await session.open() is None
        return session

    def saved(self) -> dict[str, Any]:
        return json.loads(self.state.read_text())


def run[T](scenario: Callable[[], Awaitable[T]]) -> T:
    async def bounded() -> T:
        # No test of a made-up server may hang the suite.
        async with asyncio.timeout(30):
            return await scenario()

    return asyncio.run(bounded())


async def call(
    session: McpSession, name: str, arguments: dict[str, Any]
) -> dict[str, Any]:
    result = await session.call_tool(name, arguments, 10)
    assert not isinstance(result, SessionFailure), result
    return result


@pytest.mark.parametrize("service", SERVICES)
@pytest.mark.parametrize(
    ("revision", "spoken"), [("modern", MODERN), ("legacy", LEGACY)]
)
def test_each_service_lists_its_tools_in_either_revision(
    service: str, revision: str, spoken: str, tmp_path: Path
) -> None:
    fake = Fake(tmp_path, service, revision)

    async def scenario() -> tuple[str | None, object]:
        session = await fake.opened()
        try:
            return session.revision, await session.list_tools(10)
        finally:
            await session.close()

    found, tools = run(scenario)
    assert found == spoken
    assert tools == json.loads((FAKES / service / "tools.json").read_text())


def test_a_read_answers_from_the_data_by_its_arguments(tmp_path: Path) -> None:
    fake = Fake(tmp_path, "github", "modern")

    async def scenario() -> list[dict[str, Any]]:
        session = await fake.opened()
        try:
            return [
                await call(session, "get_me", {}),
                # A number may come as 7.0, and is still pull request 7.
                await call(
                    session,
                    "pull_request_read",
                    {**PULL, "pullNumber": 7.0, "method": "get"},
                ),
                await call(
                    session, "pull_request_read", {**PULL, "method": "get_diff"}
                ),
                await call(session, "list_branches", PULL),
            ]
        finally:
            await session.close()

    me, pull, missing, unknown = run(scenario)
    assert me["structuredContent"] == {"login": "made-up-login"}
    assert json.loads(me["content"][0]["text"]) == {"login": "made-up-login"}
    assert pull["structuredContent"] == {"title": "Made-up change"}
    assert missing["isError"] is True
    assert (
        missing["content"][0]["text"]
        == "pull_request_read found nothing for 7/get_diff."
    )
    assert unknown["isError"] is True
    calls = fake.saved()["calls"]
    assert [each["tool"] for each in calls] == [
        "get_me",
        "pull_request_read",
        "pull_request_read",
        "list_branches",
    ]
    assert not any(each["changed"] for each in calls)


def test_a_pending_review_takes_comments_and_its_undo_removes_it(
    tmp_path: Path,
) -> None:
    fake = Fake(tmp_path, "github", "legacy")
    comment = {
        **PULL,
        "path": "app.py",
        "body": "Made-up note.",
        "subjectType": "LINE",
        "line": 3,
    }

    async def scenario() -> list[dict[str, Any]]:
        session = await fake.opened()
        write = "pull_request_review_write"
        try:
            made = [
                await call(session, write, {**PULL, "method": "create"}),
                await call(session, "add_comment_to_pending_review", comment),
                await call(session, write, {**PULL, "method": "create"}),
            ]
            seen = fake.saved()["items"]["reviews"]
            assert seen[0]["state"] == "PENDING"
            assert seen[0]["comments"] == [
                {
                    "path": "app.py",
                    "body": "Made-up note.",
                    "subjectType": "LINE",
                    "line": 3,
                }
            ]
            return [
                *made,
                await call(session, write, {**PULL, "method": "delete_pending"}),
                await call(session, write, {**PULL, "method": "delete_pending"}),
            ]
        finally:
            await session.close()

    created, commented, again, deleted, gone = run(scenario)
    assert "isError" not in created and "isError" not in commented
    assert again["isError"] is True
    assert deleted["structuredContent"] == {"deleted": "reviews-1"}
    # The second undo finds no pending review, as GitHub's own server does.
    assert gone["isError"] is True
    saved = fake.saved()
    assert saved["items"]["reviews"] == []
    assert [each["changed"] for each in saved["calls"]] == [
        True,
        True,
        False,
        True,
        False,
    ]
    assert not (tmp_path / "state.json.part").exists()


def test_a_submitted_review_is_no_longer_pending(tmp_path: Path) -> None:
    fake = Fake(tmp_path, "github", "modern")

    async def scenario() -> dict[str, Any]:
        session = await fake.opened()
        write = "pull_request_review_write"
        try:
            await call(session, write, {**PULL, "method": "create"})
            await call(
                session, write, {**PULL, "method": "submit_pending", "event": "COMMENT"}
            )
            return await call(session, write, {**PULL, "method": "delete_pending"})
        finally:
            await session.close()

    assert run(scenario)["isError"] is True
    assert [each["state"] for each in fake.saved()["items"]["reviews"]] == ["COMMENT"]


def test_a_star_comes_and_goes(tmp_path: Path) -> None:
    fake = Fake(tmp_path, "gmail", "modern")
    star = {"messageId": "message-1", "labelIds": ["STARRED"]}

    async def scenario() -> list[list[str]]:
        session = await fake.opened()
        try:
            await call(
                session, "label_message", {**star, "labelIds": ["STARRED", "IMPORTANT"]}
            )
            starred = fake.saved()["items"]["labels"]["message-1"]
            await call(session, "unlabel_message", star)
            return [starred, fake.saved()["items"]["labels"]["message-1"]]
        finally:
            await session.close()

    assert run(scenario) == [["IMPORTANT", "STARRED"], ["IMPORTANT"]]


@pytest.mark.parametrize(
    ("service", "kind", "make", "named", "unmake"),
    [
        ("calendar", "events", "create_event", ("id",), "google_api/delete_event"),
        ("gmail", "drafts", "create_draft", ("id", "messageId"),
         "google_api/delete_draft"),
    ],
)  # fmt: skip
def test_a_draft_and_an_event_go_by_what_their_making_gave(
    service: str, kind: str, make: str, named: tuple[str, ...], unmake: str,
    tmp_path: Path,
) -> None:  # fmt: skip
    fake = Fake(tmp_path, service, "modern")

    async def scenario() -> list[object]:
        session = await fake.opened()
        try:
            made = await call(session, make, {"summary": "Lunch"})
            there = fake.saved()["items"][kind]
            known = made["structuredContent"]
            await call(session, unmake, {name: known[name] for name in named})
            return [len(there), len(fake.saved()["items"][kind])]
        finally:
            await session.close()

    assert run(scenario) == [1, 0]


def test_pages_made_go_to_trash_by_their_ids(tmp_path: Path) -> None:
    fake = Fake(tmp_path, "notion", "modern")
    two = {"pages": [{"content": "Made-up one"}, {"content": "Made-up two"}]}

    async def scenario() -> dict[str, Any]:
        session = await fake.opened()
        try:
            made = await call(session, "notion-create-pages", two)
            ids = [page["id"] for page in made["structuredContent"]["pages"]]
            unknown = {"page_ids": ["pages-9"], "user_confirmed": True}
            refused = await call(session, "notion-delete-pages", unknown)
            assert refused["isError"] is True
            return await call(
                session,
                "notion-delete-pages",
                {"page_ids": ids, "user_confirmed": True},
            )
        finally:
            await session.close()

    assert run(scenario)["structuredContent"] == {"deleted": ["pages-1", "pages-2"]}
    pages = fake.saved()["items"]["pages"]
    assert [page.get("in_trash") for page in pages] == [True, True]


@pytest.mark.parametrize(
    ("service", "tool", "arguments", "kind"),
    [
        (
            "calendar",
            "create_event",
            {"summary": "Made-up", "startTime": "s", "endTime": "e"},
            "events",
        ),
        (
            "gmail",
            "create_draft",
            {"to": ["made-up@example.com"], "body": "Hi"},
            "drafts",
        ),
        ("notion", "notion-create-pages", {"pages": [{"content": "Made-up"}]}, "pages"),
        (
            "slack",
            "slack_send_message_draft",
            {"channel_id": "C1", "message": "Hi"},
            "drafts",
        ),
        (
            "slack",
            "slack_send_message",
            {"channel_id": "C1", "message": "Hi"},
            "messages",
        ),
        ("github", "create_branch", {**PULL, "branch": "made-up"}, "branches"),
        (
            "github",
            "push_files",
            {**PULL, "branch": "b", "message": "m", "files": []},
            "pushes",
        ),
        (
            "github",
            "create_pull_request",
            {**PULL, "title": "t", "head": "h", "base": "main"},
            "pulls",
        ),
    ],
)
def test_each_change_is_kept_in_the_state(
    service: str, tool: str, arguments: dict[str, Any], kind: str, tmp_path: Path
) -> None:
    fake = Fake(tmp_path, service, "modern")

    async def scenario() -> None:
        session = await fake.opened()
        try:
            await call(session, tool, arguments)
        finally:
            await session.close()

    run(scenario)
    (kept,) = fake.saved()["items"][kind]
    assert kept["id"] == f"{kind}-1"
    page = arguments["pages"][0] if service == "notion" else arguments
    assert {key: kept[key] for key in page} == page


def test_an_id_is_never_given_twice(tmp_path: Path) -> None:
    fake = Fake(tmp_path, "github", "modern")
    other = {**PULL, "pullNumber": 8}

    async def scenario() -> None:
        session = await fake.opened()
        write = "pull_request_review_write"
        try:
            await call(session, write, {**PULL, "method": "create"})
            await call(session, write, {**other, "method": "create"})
            await call(session, write, {**PULL, "method": "delete_pending"})
            await call(session, write, {**other, "method": "submit_pending"})
            await call(session, write, {**PULL, "method": "create"})
        finally:
            await session.close()

    run(scenario)
    assert [each["id"] for each in fake.saved()["items"]["reviews"]] == [
        "reviews-2",
        "reviews-3",
    ]


def test_a_tool_the_service_does_not_have_is_refused(tmp_path: Path) -> None:
    fake = Fake(tmp_path, "slack", "modern")

    async def scenario() -> object:
        session = await fake.opened()
        try:
            return await session.call_tool("send_message", {}, 10)
        finally:
            await session.close()

    found = run(scenario)
    assert isinstance(found, SessionFailure)
    assert (found.kind, found.code) == ("protocol_error", -32602)
    assert fake.saved()["calls"] == []


def test_a_server_started_again_keeps_what_it_did(tmp_path: Path) -> None:
    fake = Fake(tmp_path, "slack", "modern")
    draft = {"channel_id": "C1", "message": "Hi"}

    async def once() -> None:
        session = await fake.opened()
        try:
            await call(session, "slack_send_message_draft", draft)
        finally:
            await session.close()

    run(once)
    run(once)
    assert [each["id"] for each in fake.saved()["items"]["drafts"]] == [
        "drafts-1",
        "drafts-2",
    ]
