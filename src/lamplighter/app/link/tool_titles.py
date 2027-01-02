"""The words for what an account's tools do, as the page of the account says them.

The card that asks for your yes stands under that page, so it says "write
drafts" as the page does, and not "create draft", which is the tool's name.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from lamplighter.core import Account
from lamplighter.ports.owner_records import ActionClass, ConnectorTool


@dataclass(frozen=True, slots=True)
class TitledTool:
    """A tool as its title takes it to be. The title holds only while it is so."""

    name: str
    action_class: ActionClass = "read"
    seen_by_others: bool = False
    can_undo: bool = False


@dataclass(frozen=True, slots=True)
class ToolTitle:
    """What some tools of an app do for you together, and which they are."""

    title: str
    tools: tuple[TitledTool, ...]


def _reads(*names: str) -> tuple[TitledTool, ...]:
    return tuple(TitledTool(name) for name in names)


def _undone(name: str) -> tuple[TitledTool, ...]:
    return (TitledTool(name, "compensable", can_undo=True),)


def _sends(name: str) -> tuple[TitledTool, ...]:
    return (TitledTool(name, "external_message", seen_by_others=True),)


# The same titles as the app's, in AccountTable.swift. A test holds them equal.
TOOL_TITLES: Mapping[str, tuple[ToolTitle, ...]] = {
    "gmail": (
        ToolTitle(
            "Read your email",
            _reads(
                "search_threads",
                "get_thread",
                "get_message",
                "list_labels",
                "list_drafts",
                "get_draft",
            ),
        ),
        ToolTitle("Write drafts", _undone("create_draft")),
        ToolTitle("Attach sheets to drafts", _undone("draft_with_sheet")),
        ToolTitle("Send email", _sends("send_email")),
        ToolTitle("Email a file you send from here", _sends("send_file")),
        ToolTitle("Star messages", _undone("star")),
    ),
    "calendar": (
        ToolTitle(
            "See your calendars",
            _reads("list_calendars", "list_events", "get_event", "suggest_time"),
        ),
        ToolTitle("Add private events", _undone("add_event")),
    ),
    "drive": (ToolTitle("Put copies there", _undone("save_copy")),),
    "notion": (
        ToolTitle("Read your pages", _reads("search", "fetch")),
        ToolTitle("Add private pages", _undone("create_page")),
    ),
    "slack": (
        ToolTitle(
            "Read messages",
            _reads("search", "read_channel", "read_thread", "search_channels"),
        ),
        ToolTitle("Save drafts", (TitledTool("save_draft", "irreversible"),)),
        ToolTitle("Send messages", _sends("send_message")),
    ),
    "github": (
        ToolTitle(
            "Read code and history",
            _reads("get_file_contents", "list_branches", "list_commits", "get_commit"),
        ),
        ToolTitle(
            "Read issues and pull requests",
            _reads(
                "issue_read",
                "list_issues",
                "pull_request_read",
                "list_pull_requests",
                "search_pull_requests",
                "get_me",
            ),
        ),
        ToolTitle(
            "Draft reviews",
            (
                *_undone("review_draft"),
                TitledTool("review_comment", "irreversible"),
            ),
        ),
        ToolTitle("Submit reviews", _sends("review_submit")),
        ToolTitle(
            "Push to a branch",
            (
                TitledTool("create_branch", "irreversible", seen_by_others=True),
                TitledTool("push_files", "irreversible", seen_by_others=True),
            ),
        ),
        ToolTitle("Open pull requests", _sends("create_pull_request")),
    ),
}


def plain_names(
    account: Account, tools: Sequence[ConnectorTool]
) -> list[tuple[str, bool]]:
    """Name the tools of an account as its page titles them.

    Beside each name is whether others can see what it does. A title is used
    only when `tools` holds all that it stands for, and each is as the title
    takes it to be. Any other tool goes by its own name.
    """
    left = {tool.name.removeprefix(f"{account.id}__"): tool for tool in tools}
    names: list[tuple[str, bool]] = []
    for title in TOOL_TITLES.get(account.service, ()):
        if all(_is_as_titled(left.get(each.name), each) for each in title.tools):
            seen = [left.pop(each.name).seen_by_others for each in title.tools]
            names.append((title.title[0].lower() + title.title[1:], any(seen)))
    names += [
        (name.replace("_", " "), tool.seen_by_others) for name, tool in left.items()
    ]
    return names


def _is_as_titled(tool: ConnectorTool | None, titled: TitledTool) -> bool:
    return tool is not None and (
        tool.action_class,
        tool.seen_by_others,
        tool.can_undo,
    ) == (titled.action_class, titled.seen_by_others, titled.can_undo)
