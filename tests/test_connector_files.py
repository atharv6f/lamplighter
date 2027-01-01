"""The six shipped mapping files pass the reader's checks, row by row.

The fourth check runs against the bench's made-up tools, which keep the
real servers' tool and argument names.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.slack_tools import CHANNEL_NAME
from lamplighter.app.connector_approval import approved
from lamplighter.app.connector_file import (
    FileLimits,
    MappedRow,
    MappingFile,
    read_mapping,
)
from lamplighter.app.connector_offers import FILES
from lamplighter.app.main import extra_tools
from lamplighter.ports import (
    ConfirmRule,
    ConnectorServer,
    HttpServer,
    LookUp,
    OAuthSignIn,
    SendRule,
    StaticSignIn,
    StdioServer,
)

ROOT = Path(__file__).resolve().parent.parent
ON_THIS_MAC = ROOT / "scripts" / "measure" / "github_on_this_mac.toml"
FAKES = ROOT / "bench" / "connectors"
GITHUB_PROGRAM = "/usr/local/bin/github-mcp-server"
GITHUB = "https://api.githubcopilot.com/mcp/"

# Each row: its class, whether others see what it sends, and its undo tool.
ROWS: dict[str, dict[str, tuple[str, bool, str | None]]] = {
    "calendar": {
        "list_calendars": ("read", False, None),
        "list_events": ("read", False, None),
        "get_event": ("read", False, None),
        "suggest_time": ("read", False, None),
        "add_event": ("compensable", False, "google_api/delete_event"),
    },
    "gmail": {
        "search_threads": ("read", False, None),
        "get_thread": ("read", False, None),
        "get_message": ("read", False, None),
        "list_labels": ("read", False, None),
        "list_drafts": ("read", False, None),
        "get_draft": ("read", False, None),
        "create_draft": ("compensable", False, "google_api/delete_draft"),
        "draft_with_sheet": ("compensable", False, "google_api/delete_draft"),
        "send_email": ("external_message", True, None),
        "send_file": ("external_message", True, None),
        "star": ("compensable", False, "unlabel_message"),
    },
    "drive": {"save_copy": ("compensable", False, "trash_file")},
    "github": {
        "pull_request_read": ("read", False, None),
        "get_file_contents": ("read", False, None),
        "list_pull_requests": ("read", False, None),
        "get_me": ("read", False, None),
        "review_draft": ("compensable", False, "pull_request_review_write"),
        "review_comment": ("irreversible", False, None),
        "review_submit": ("external_message", True, None),
        "list_branches": ("read", False, None),
        "list_commits": ("read", False, None),
        "get_commit": ("read", False, None),
        "create_branch": ("irreversible", True, None),
        "push_files": ("irreversible", True, None),
        "create_pull_request": ("external_message", True, None),
        "issue_read": ("read", False, None),
        "list_issues": ("read", False, None),
        "search_pull_requests": ("read", False, None),
    },
    "notion": {
        "search": ("read", False, None),
        "fetch": ("read", False, None),
        "create_page": ("compensable", False, "notion-delete-pages"),
    },
    "slack": {
        "search": ("read", False, None),
        "read_channel": ("read", False, None),
        "read_thread": ("read", False, None),
        "search_channels": ("read", False, None),
        "save_draft": ("irreversible", False, None),
        "send_message": ("external_message", True, None),
    },
}


PULL = ("owner", "repo", "pullNumber")
# Each row that changes something: its server tool, the values it fixes,
# the arguments it drops and the ones that name its target. These keep a
# write as small as its class and the policy take it to be.
WRITES: dict[
    str, dict[str, tuple[str, dict[str, object], set[str], tuple[str, ...]]]
] = {
    "calendar": {
        "add_event": (
            "create_event",
            {
                "calendarId": "primary",
                "notificationLevel": "NONE",
                "visibility": "private",
                "eventType": "DEFAULT",
            },
            {
                "attendees",
                "attendeeEmails",
                "guestPermissions",
                "addGoogleMeetUrl",
                "googleMeetUrl",
            },
            (),
        ),
    },
    "drive": {"save_copy": ("google_api/save_copy", {}, set(), ())},
    "gmail": {
        "create_draft": ("create_draft", {}, set(), ("to",)),
        "draft_with_sheet": ("google_api/draft_with_file", {}, set(), ("to",)),
        "send_email": ("google_api/send_email", {}, set(), ("to",)),
        "send_file": ("google_api/send_file", {}, set(), ("to",)),
        "star": ("label_message", {"labelIds": ["STARRED"]}, set(), ("messageId",)),
    },
    "github": {
        "review_draft": (
            "pull_request_review_write",
            {"method": "create"},
            {"event", "threadId"},
            PULL,
        ),
        "review_comment": ("add_comment_to_pending_review", {}, set(), PULL),
        "review_submit": (
            "pull_request_review_write",
            {"method": "submit_pending"},
            {"threadId", "commitID"},
            PULL,
        ),
        "create_branch": ("create_branch", {}, set(), ("owner", "repo", "branch")),
        "push_files": ("push_files", {}, set(), ("owner", "repo", "branch")),
        "create_pull_request": ("create_pull_request", {}, set(), ("owner", "repo")),
    },
    "notion": {
        "create_page": (
            "notion-create-pages",
            {"creation_mode": "draft", "allow_async": False},
            {"parent", "position"},
            (),
        ),
    },
    "slack": {
        "save_draft": ("slack_send_message_draft", {}, set(), ("channel_id",)),
        "send_message": ("slack_send_message", {}, set(), ("channel_id",)),
    },
}


def read_shipped(server: str, tmp_path: Path) -> MappingFile:
    """Read a shipped file as the reader would."""
    return _read(server, (FILES / f"{server}.toml").read_text(), tmp_path)


def _read(server: str, text: str, tmp_path: Path) -> MappingFile:
    limits = FileLimits(30_000, str(tmp_path / "python"), str(tmp_path / "fake.py"))
    read = read_mapping(server, text.encode(), limits)
    assert isinstance(read, MappingFile), read
    return read


def test_there_is_one_file_for_each_server() -> None:
    assert sorted(path.stem for path in FILES.glob("*.toml")) == sorted(ROWS)


@pytest.mark.parametrize("server", sorted(ROWS))
def test_each_file_has_its_rows(server: str, tmp_path: Path) -> None:
    read = read_shipped(server, tmp_path)
    rows = {
        row.model_name.split("__", 1)[1]: (
            row.action_class,
            row.seen_by_others,
            row.undo.tool if row.undo is not None else None,
        )
        for row in read.rows
    }
    assert rows == ROWS[server]


@pytest.mark.parametrize("server", sorted(ROWS))
def test_each_file_fits_the_bench_s_made_up_tools(server: str, tmp_path: Path) -> None:
    tools = json.loads((FAKES / server / "tools.json").read_text())
    definitions = {tool["name"]: tool for tool in tools}
    fitted = approved(read_shipped(server, tmp_path), definitions)
    assert isinstance(fitted, ConnectorServer), fitted


@pytest.mark.parametrize("server", sorted(ROWS))
def test_the_made_up_servers_list_the_app_s_own_tools_as_they_are(
    server: str, tmp_path: Path
) -> None:
    tools = json.loads((FAKES / server / "tools.json").read_text())
    transport = read_shipped(server, tmp_path).transport
    assert isinstance(transport, HttpServer)
    own = extra_tools(transport.url, InMemoryBlobStore(1))
    ours = ("google_api/", "slack_api/")
    added = [tool for tool in tools if tool["name"].startswith(ours)]
    assert added == ([] if own is None else own.listed())


def test_only_slack_s_send_asks_what_its_channel_is_called(tmp_path: Path) -> None:
    rows = [row for server in ROWS for row in read_shipped(server, tmp_path).rows]
    asking = {row.model_name: row.named_by for row in rows if row.named_by is not None}
    assert asking == {"slack__send_message": CHANNEL_NAME}


def test_only_a_slack_message_and_an_email_can_go_out_by_a_job_itself(
    tmp_path: Path,
) -> None:
    # A pull request is asked about each time, whatever you agreed to.
    can = {
        row.model_name: row.sends
        for server in ROWS
        for row in read_shipped(server, tmp_path).rows
        if row.sends is not None
    }
    channels = LookUp("slack__search_channels", "query", "Name:", "ID:")
    assert can == {
        "slack__send_message": SendRule("channel_id", ("message",), channels),
        "gmail__send_email": SendRule("to", ("subject", "body"), None),
    }


def test_notion_s_search_takes_words_alone(tmp_path: Path) -> None:
    tools = json.loads((FAKES / "notion" / "tools.json").read_text())
    fitted = approved(
        read_shipped("notion", tmp_path), {tool["name"]: tool for tool in tools}
    )
    assert isinstance(fitted, ConnectorServer), fitted
    search = next(row for row in fitted.rows if row.model_name == "notion__search")
    properties = search.arguments_schema["properties"]
    assert isinstance(properties, dict)
    assert sorted(properties) == ["query", "query_type"]


def test_notion_makes_no_more_pages_than_its_undo_takes(tmp_path: Path) -> None:
    tools = json.loads((FAKES / "notion" / "tools.json").read_text())
    definitions = {tool["name"]: tool for tool in tools}
    fitted = approved(read_shipped("notion", tmp_path), definitions)
    assert isinstance(fitted, ConnectorServer), fitted
    row = next(row for row in fitted.rows if row.model_name == "notion__create_page")
    pages: Any = row.arguments_schema["properties"]
    undo_takes = definitions["notion-delete-pages"]["inputSchema"]["properties"]
    assert pages["pages"]["maxItems"] == undo_takes["page_ids"]["maxItems"] == 20


def test_github_is_reached_at_its_own_server_with_a_typed_token(
    tmp_path: Path,
) -> None:
    read = read_shipped("github", tmp_path)
    assert read.transport == HttpServer("http", GITHUB)
    assert read.sign_in == StaticSignIn("static")
    sets = sorted(found.full_name for found in read.sets)
    assert sets == ["github.code", "github.issues", "github.review"]


def test_the_measured_github_file_has_the_shipped_file_s_rows(tmp_path: Path) -> None:
    # The reader needs the program to be a file, and this machine has none.
    program = tmp_path / "github-mcp-server"
    program.write_bytes(b"made-up program")
    text = ON_THIS_MAC.read_text()
    assert text.count(GITHUB_PROGRAM) == 2
    read = _read("github", text.replace(GITHUB_PROGRAM, str(program)), tmp_path)
    assert isinstance(read.transport, StdioServer)
    assert read.transport.command[1:] == (
        "stdio",
        "--toolsets=context,repos,pull_requests,issues",
    )
    assert read.transport.token_env == "GITHUB_PERSONAL_ACCESS_TOKEN"
    assert isinstance(read.sign_in, StaticSignIn)
    # A hash no program has, so the server never starts until you put its own.
    assert read.transport.command_sha256 == "0" * 64
    shipped = read_shipped("github", tmp_path)
    assert (read.rows, read.sets) == (shipped.rows, shipped.sets)


def test_the_google_files_ask_for_a_refresh_token(tmp_path: Path) -> None:
    for server in ("calendar", "gmail"):
        sign_in = read_shipped(server, tmp_path).sign_in
        assert isinstance(sign_in, OAuthSignIn)
        assert sign_in.extra_authorization == {
            "access_type": "offline",
            "prompt": "select_account consent",
        }


def test_only_google_s_mail_and_calendar_let_their_server_ask_you(
    tmp_path: Path,
) -> None:
    # Your yes answers "allow once", never an answer that would stand for
    # later calls.
    confirms = {server: read_shipped(server, tmp_path).confirm for server in ROWS}
    google = ConfirmRule(field="approval_choice", yes="ALLOW_ONCE")
    assert confirms == {
        "calendar": google,
        "drive": None,
        "gmail": google,
        "github": None,
        "notion": None,
        "slack": None,
    }


def test_each_compensable_row_names_what_its_undo_needs(
    tmp_path: Path,
) -> None:
    star = _row(read_shipped("gmail", tmp_path), "star")
    assert star.undo is not None
    assert star.undo.fixed == {"labelIds": ["STARRED"]}
    assert star.undo.from_arguments == {"messageId": "messageId"}
    undo = _row(read_shipped("github", tmp_path), "review_draft").undo
    assert undo is not None
    assert undo.fixed == {"method": "delete_pending"}
    assert undo.from_arguments == {
        "owner": "owner",
        "repo": "repo",
        "pullNumber": "pullNumber",
    }
    pages = _row(read_shipped("notion", tmp_path), "create_page").undo
    assert pages is not None
    # The tool asks whether the person confirmed it, and the yes to the undo
    # is that confirmation.
    assert pages.fixed == {"user_confirmed": True}
    assert pages.from_result_items == {"page_ids": ("/pages", "/id")}


@pytest.mark.parametrize("server", sorted(ROWS))
def test_each_write_row_calls_its_tool_held_as_the_file_says(
    server: str, tmp_path: Path
) -> None:
    writes = {
        row.model_name.split("__", 1)[1]: (
            row.server_tool,
            dict(row.fixed),
            set(row.drop),
            tuple(row.target),
        )
        for row in read_shipped(server, tmp_path).rows
        if row.action_class != "read"
    }
    assert writes == WRITES[server]


def _row(read: MappingFile, name: str) -> MappedRow:
    (found,) = [row for row in read.rows if row.model_name.endswith(f"__{name}")]
    return found


def test_no_chat_is_given_the_tools_that_only_the_app_uses(tmp_path: Path) -> None:
    by_hand = {
        row.model_name
        for server in ROWS
        for read in [read_shipped(server, tmp_path)]
        for row in read.rows
        if row.set_name in {each.full_name for each in read.sets if each.by_hand}
    }
    assert by_hand == {"drive__save_copy", "gmail__send_file"}
