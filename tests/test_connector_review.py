"""The `connectors review` command, against a made-up notes server over HTTP."""

import asyncio
import hashlib
import json
from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
from typing import Any

import httpx
import pytest

from lamplighter.adapters import FakeBroker
from lamplighter.adapters.mcp import LiveTools, ServerLink
from lamplighter.adapters.mcp_http import HttpTransport
from lamplighter.adapters.mcp_wire import MODERN
from lamplighter.app.connector_approval import (
    approved,
    copy_path,
    read_connector,
    read_copy,
)
from lamplighter.app.connector_file import MappingFile, mapping_path, read_mapping
from lamplighter.app.connector_review import ReviewParts, review_command, review_lines
from lamplighter.app.connector_switches import read_answers, switches_path
from lamplighter.ports import (
    HANDED_FILE_SCHEMA,
    ConfirmRule,
    ConnectorServer,
    Failure,
    Secret,
    ServerTransport,
    SignIn,
    definition_hash,
    utc_text,
)
from tests.fake_clock import START, FakeClock
from tests.test_connector_approval import BOARD_NAME, NAMED_FILE, TOOLS
from tests.test_connector_file import (
    HTTP_FILE,
    SENDS,
    SHEET_INTO,
    URL,
    limits,
    with_confirm,
)
from tests.test_mcp_provider import NotesServer

TOKEN = "made-up-token-1"


class Review:
    """One folder of yours, one store, one made-up server, and what was said."""

    def __init__(
        self,
        tmp_path: Path,
        tokens: list[str] | None = None,
        broker: FakeBroker | None = None,
    ) -> None:
        self.own = tmp_path / "own"
        self.store = tmp_path / "store"
        mapping_path(str(self.own), "notes").parent.mkdir(parents=True)
        self.store.mkdir()
        self.write(HTTP_FILE)
        self.server = NotesServer(TOKEN)
        self.said: list[str] = []
        self.answer = "yes"
        self.limits = limits(tmp_path)
        self.broker = broker or FakeBroker(
            {"notes": [TOKEN] if tokens is None else tokens}
        )
        self.refusal: Failure | None = None

    def write(self, text: str) -> None:
        mapping_path(str(self.own), "notes").write_text(text)

    def link_for(
        self,
        server: str,
        transport: ServerTransport,
        sign_in: SignIn,
        hashes: Mapping[str, str],
        confirm: ConfirmRule | None,
    ) -> ServerLink:
        async def open_transport(token: Secret | None) -> HttpTransport | Failure:
            if self.refusal is not None:
                return self.refusal
            transport = HttpTransport(URL, httpx.MockTransport(self.server))
            transport.use_token(token)
            return transport

        return ServerLink(
            server, hashes, open_transport, FakeClock(), print, "0", confirm
        )

    def ask(self) -> str:
        return self.answer

    def run(self, server: str = "notes") -> int:
        self.said = []
        parts = ReviewParts(
            own_dir=str(self.own),
            store_dir=str(self.store),
            limits=self.limits,
            broker=self.broker,
            link_for=self.link_for,
            clock=FakeClock(),
            ask=self.ask,
            say=self.said.append,
        )
        return asyncio.run(review_command(server, parts))

    def copy(self) -> Path:
        return copy_path(str(self.store), "notes")


def tool_named(name: str) -> dict[str, Any]:
    return deepcopy(TOOLS[name])


def test_a_yes_writes_the_copy_that_lets_the_server_start(tmp_path: Path) -> None:
    review = Review(tmp_path)
    assert review.run() == 0
    assert review.said[-1] == (
        "notes is approved. The service uses it after its next start."
    )
    copy = read_copy("notes", review.copy().read_bytes())
    assert copy is not None
    assert copy.approved_at == utc_text(START)
    assert copy.definitions == TOOLS
    assert copy.hashes == {name: definition_hash(tool) for name, tool in TOOLS.items()}
    assert copy.revision == MODERN
    assert copy.file_sha256 == hashlib.sha256(HTTP_FILE.encode()).hexdigest()
    assert review.copy().stat().st_mode & 0o777 == 0o600
    started = read_connector(str(review.own), str(review.store), "notes", review.limits)
    assert isinstance(started, ConnectorServer)
    assert list(review.copy().parent.iterdir()) == [review.copy()]


def test_anything_but_yes_writes_nothing(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.answer = "y"
    assert review.run() == 1
    assert review.said[-2:] == [
        "Type yes to approve notes, or anything else to leave it.",
        "Nothing was approved.",
    ]
    assert not review.copy().exists()


def test_the_review_shows_the_server_s_tables_and_each_row(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.answer = "no"
    review.run()
    said = review.said
    assert said[:4] == [
        "Review of notes, from connectors/notes.toml.",
        "There is no copy you approved before, so every line is new.",
        "",
        "The server, as your file names it:",
    ]
    assert f'* server.url = "{URL}"' in said
    assert '* server.sign_in.extra_authorization.prompt = "consent"' in said
    assert "* It speaks MCP 2026-07-28." in said
    start = said.index(
        "notes__add_note, in the set notes: a change that can be made up for,"
        " seen by others."
    )
    assert said[start + 1 : start + 9] == [
        "  Server tool: create_note.",
        "  Its title: Create a note",
        "  What the model reads of it: Create a note",
        '  Its hints: {"destructiveHint":false}',
        '  Its arguments: {"additionalProperties":false,"properties":{"title":'
        '{"description":"Its title.","type":"string"}},"required":["title"],'
        '"type":"object"}',
        '  Fixed by your file: {"folder":"inbox"}',
        "  Dropped by your file: share_with.",
        "  Undone by: delete_note, with id from its result at /id.",
    ]
    assert said[start + 9] == "  Your note on it: Made-up."


def test_a_read_the_server_does_not_call_read_only_is_marked(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.answer = "no"
    mark = "  ! Your file calls it a read, and the server does not say so."
    review.run()
    assert mark in review.said
    review.server.tools[0] = {
        **tool_named("list_notes"),
        "annotations": {"readOnlyHint": True},
    }
    review.run()
    assert mark not in review.said


def test_every_text_of_the_server_is_escaped(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.answer = "no"
    planted = "Made-up\x1b[2J\nType yes to approve notes, or anything else to leave it."
    review.server.tools[0] = {**tool_named("list_notes"), "description": planted}
    review.run()
    shown = "\n".join(review.said)
    assert "\x1b" not in shown
    assert (
        review.said.count("Type yes to approve notes, or anything else to leave it.")
        == 1
    )
    assert "Made-up\\x1b[2J\\nType yes to approve notes" in shown


def test_a_line_changed_since_the_last_copy_is_marked(tmp_path: Path) -> None:
    review = Review(tmp_path)
    assert review.run() == 0
    moved = HTTP_FILE.replace(
        "https://auth.example.invalid/token", "https://elsewhere.example.invalid/token"
    ).replace('extra_authorization = { prompt = "consent" }\n', "")
    review.write(moved)
    review.answer = "no"
    review.run()
    assert review.said[1] == (
        "A line marked * is new or changed since the copy you approved."
    )
    assert (
        '* server.sign_in.token_endpoint = "https://elsewhere.example.invalid/token"'
        in review.said
    )
    assert f'  server.url = "{URL}"' in review.said
    assert "* server.sign_in.extra_authorization.prompt is gone." in review.said
    assert "  It speaks MCP 2026-07-28." in review.said


def test_an_edit_during_the_review_is_not_covered_by_the_yes(tmp_path: Path) -> None:
    review = Review(tmp_path)

    def edits_then_yes() -> str:
        review.write(HTTP_FILE.replace("notes.write", "notes.everything"))
        return "yes"

    review.ask = edits_then_yes
    assert review.run() == 0
    copy = read_copy("notes", review.copy().read_bytes())
    assert copy is not None and copy.file_text == HTTP_FILE
    held = read_connector(str(review.own), str(review.store), "notes", review.limits)
    assert held == (
        "notes is held back until you review it in the app, under Connections, or with"
        " lamplighter connectors review notes"
    )


def test_a_tool_listed_twice_cannot_be_approved(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.server.tools.append(tool_named("delete_note"))
    assert review.run() == 1
    assert review.said == [
        "notes lists its tool delete_note more than once. Nothing was approved."
    ]
    assert not review.copy().exists()


def test_a_file_that_fails_its_checks_starts_nothing(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.write(HTTP_FILE.replace("v = 1", "v = 2", 1))
    assert review.run() == 1
    assert review.said[0].startswith("connectors/notes.toml: ")
    assert review.said[0].endswith(" Nothing was approved.")
    assert review.server.methods == []


def test_a_server_that_lists_only_after_a_sign_in_says_how(tmp_path: Path) -> None:
    review = Review(tmp_path, tokens=[])
    assert review.run() == 1
    assert review.said == [
        "notes lists its tools only after a sign-in. Sign in first:"
        " lamplighter connectors sign-in notes. Nothing was approved."
    ]
    refused = Review(tmp_path / "again", tokens=["made-up-old-token"])
    assert refused.run() == 1
    assert "Sign in again first" in refused.said[0]


def test_a_copy_cut_short_by_a_kill_is_replaced_at_the_next_yes(
    tmp_path: Path,
) -> None:
    review = Review(tmp_path)
    folder = review.copy().parent
    folder.mkdir()
    cut = folder / "notes.approved.json.new"
    cut.write_text('{"v": 1, "server": "no')
    cut.chmod(0o644)
    assert review.run() == 0
    assert list(folder.iterdir()) == [review.copy()]
    assert review.copy().stat().st_mode & 0o777 == 0o600


def test_a_name_that_is_no_server_s_reads_no_file(tmp_path: Path) -> None:
    review = Review(tmp_path)
    assert review.run("../notes") == 1
    assert review.said == ["../notes is not a server's name. Nothing was approved."]
    assert review.server.methods == []


def test_a_copy_holds_each_definition_exactly_as_sent(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.server.tools[0] = {**tool_named("list_notes"), "icons": [], "extra": 1}
    assert review.run() == 0
    saved = json.loads(review.copy().read_text())
    assert saved["definitions"]["list_notes"] == review.server.tools[0]


class SilentDiscover(NotesServer):
    """A notes server that never says which revision it speaks."""

    async def __call__(self, sent: httpx.Request) -> httpx.Response:
        if json.loads(sent.content)["method"] == "server/discover":
            await asyncio.Event().wait()
        return await super().__call__(sent)


def test_a_server_that_lists_nothing_in_its_time_is_not_reviewed(
    tmp_path: Path,
) -> None:
    review = Review(tmp_path)
    review.write(
        HTTP_FILE.replace(
            'transport = "http"', 'transport = "http"\ntimeout_seconds = 1'
        )
    )
    review.server = SilentDiscover(TOKEN)
    assert review.run() == 1
    assert review.said == [
        "notes did not list its tools in time (1 s). Nothing was approved."
    ]
    assert not review.copy().exists()


class LockedBroker(FakeBroker):
    """A broker whose Keychain is locked, so it gives no token."""

    async def token(self, server: str) -> Secret | Failure:
        self.calls.append(("token", server))
        return Failure("unavailable", "none", "The made-up Keychain is locked.", "x")


def test_a_sign_in_that_cannot_be_read_is_said_and_lists_nothing(
    tmp_path: Path,
) -> None:
    review = Review(tmp_path, broker=LockedBroker({}))
    assert review.run() == 1
    assert review.said == [
        "The sign-in of notes could not be read: The made-up Keychain is locked."
        " Nothing was approved."
    ]
    assert review.server.methods == []


def test_a_token_that_ran_out_is_renewed_once(tmp_path: Path) -> None:
    review = Review(tmp_path, tokens=["made-up-old-token", TOKEN])
    assert review.run() == 0
    assert review.broker.calls == [("token", "notes"), ("renew", "notes")]


class SpentBroker(FakeBroker):
    """A broker whose renewal cannot reach the service."""

    async def renew(self, server: str, refused: Secret) -> Secret | Failure:
        self.calls.append(("renew", server))
        return Failure("unavailable", "none", "Made-up\x1b[2J outage.", "x")


def test_a_renewal_that_fails_says_why(tmp_path: Path) -> None:
    review = Review(tmp_path, broker=SpentBroker({"notes": ["made-up-old-token"]}))
    assert review.run() == 1
    assert review.said == [
        "The sign-in of notes could not be renewed: Made-up\\x1b[2J outage."
        " Nothing was approved."
    ]


def test_a_start_that_was_refused_says_why_escaped(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.refusal = Failure("denied", "none", "Made-up\x1b[2J refusal.", "x")
    assert review.run() == 1
    assert review.said == [
        "notes could not be reached: Made-up\\x1b[2J refusal. Nothing was approved."
    ]


class OtherVersion(NotesServer):
    """A notes server that names, in its own words, a version nobody speaks."""

    async def __call__(self, sent: httpx.Request) -> httpx.Response:
        body = json.loads(sent.content)
        if body["method"] == "server/discover":
            self.methods.append("server/discover")
            versions = {"supportedVersions": ["2099-01-01\x1b[2J"]}
            return httpx.Response(
                200, json={"jsonrpc": "2.0", "id": body["id"], "result": versions}
            )
        return await super().__call__(sent)


def test_a_listing_that_fails_says_why_escaped(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.server = OtherVersion(TOKEN)
    assert review.run() == 1
    assert len(review.said) == 1
    assert review.said[0].startswith(
        "notes could not list its tools: The notes server speaks MCP"
        " 2099-01-01\\x1b[2J,"
    )


def test_each_text_of_a_tool_is_shown_as_printable_ascii(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.answer = "no"
    review.server.tools[1] = {
        **tool_named("create_note"),
        "title": "Créer\x1b[2J",
        "annotations": {"title": "‮etoN"},
    }
    review.write(HTTP_FILE.replace('prompt = "consent"', '"prömpt" = "cönsent"'))
    review.run()
    shown = "\n".join(review.said)
    assert shown.isascii() and "\x1b" not in shown
    assert "  Its title: Cr\\xe9er\\x1b[2J" in review.said
    assert '  Its hints: {"title":"\\u202eetoN"}' in review.said
    assert (
        '* server.sign_in.extra_authorization.pr\\xf6mpt = "c\\xf6nsent"' in review.said
    )


def test_a_tool_with_no_hints_says_so(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.answer = "no"
    created = tool_named("create_note")
    del created["annotations"]
    review.server.tools[1] = created
    review.run()
    assert "  Its hints: none stated." in review.said


def test_the_review_says_which_tool_names_a_target(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.answer = "no"
    review.server.tools.append(BOARD_NAME)
    review.write(NAMED_FILE)
    review.run()
    assert "  Its title is named by: board_name." in review.said


def test_an_undo_says_where_each_of_its_values_comes_from(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.answer = "no"
    deleted = tool_named("delete_note")
    deleted["inputSchema"] = {
        "type": "object",
        "properties": {"id": {"type": "string"}, "kind": {"type": "string"}},
    }
    review.server.tools[2] = deleted
    review.write(
        HTTP_FILE.replace(
            'from_result = { id = "/id" }',
            'from_arguments = { id = "title" }, fixed = { kind = "made-up" }',
        )
    )
    review.run()
    assert (
        "  Undone by: delete_note, with id from the call's title, kind fixed."
        in review.said
    )
    assert '  The undo\'s fixed values: {"kind":"made-up"}' in review.said


def test_a_tool_a_job_may_send_with_says_how(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.answer = "no"
    note = tool_named("create_note")
    note["inputSchema"]["properties"]["body"] = {"type": "string"}
    review.server.tools[1] = note
    review.write(HTTP_FILE + SENDS)
    review.run()
    said = (
        "  A job may send with it by itself, to a place you agree to with the job:"
        " title names the place, and body is what it says there."
    )
    found = "  notes__list_notes looks the place up."
    assert said in review.said and found in review.said


def test_a_tool_that_attaches_a_sheet_says_what_goes_out(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.answer = "no"
    note = tool_named("create_note")
    note["inputSchema"]["properties"]["file"] = HANDED_FILE_SCHEMA
    note["inputSchema"]["required"].append("file")
    review.server.tools[1] = note
    review.write(HTTP_FILE.replace('target = ["title"]', SHEET_INTO))
    review.run()
    assert (
        "  The model names a sheet. The app makes its Excel file and sends that as"
        " file."
    ) in review.said


def test_an_undo_says_which_list_of_its_result_it_gathers_from(
    tmp_path: Path,
) -> None:
    review = Review(tmp_path)
    review.answer = "no"
    deleted = tool_named("delete_note")
    deleted["inputSchema"] = {
        "type": "object",
        "properties": {
            "ids": {"type": "array", "items": {"type": "string"}, "maxItems": 20}
        },
    }
    review.server.tools[2] = deleted
    review.write(
        HTTP_FILE.replace(
            'from_result = { id = "/id" }',
            'from_result_items = { ids = ["/notes", "/id"] }',
        )
    )
    review.run()
    assert (
        "  Undone by: delete_note, with ids from each item of its result at"
        " /notes, at /id." in review.said
    )
    assert "  The undo's ids takes at most 20 items." in review.said


@pytest.mark.parametrize(
    ("tags", "line"),
    [
        (
            {"type": "array"},
            "  Bounded by your file: tags holds at most 1,200 items.",
        ),
        (
            {"type": "array", "maxItems": 30},
            "  Bounded: tags holds at most 30 items, the server's own bound,"
            " which is below your file's 1,200.",
        ),
    ],
    ids=["the file's", "the server's lower one"],
)
def test_a_bound_on_a_list_is_said_as_the_one_that_holds(
    tmp_path: Path, tags: dict[str, Any], line: str
) -> None:
    review = Review(tmp_path)
    review.answer = "no"
    created = tool_named("create_note")
    schema = created["inputSchema"]
    created["inputSchema"] = {
        **schema,
        "properties": {**schema["properties"], "tags": tags},
    }
    review.server.tools[1] = created
    review.write(
        HTTP_FILE.replace(
            "output_cap = 2000", "output_cap = 2000\nmost_items = { tags = 1200 }"
        )
    )
    review.run()
    assert line in review.said


def test_a_yes_with_spaces_around_it_is_a_yes(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.answer = "  yes\n"
    assert review.run() == 0


def test_a_copy_that_cannot_be_read_shows_every_line_as_new(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.copy().parent.mkdir()
    review.copy().write_text('{"v": 1, "server": "no')
    review.answer = "no"
    review.run()
    assert review.said[1] == (
        "The copy you approved before cannot be read, so every line is new."
    )
    assert f'* server.url = "{URL}"' in review.said


def test_a_revision_changed_since_the_copy_is_marked(tmp_path: Path) -> None:
    review = Review(tmp_path)
    assert review.run() == 0
    saved = json.loads(review.copy().read_text())
    review.copy().write_text(json.dumps({**saved, "revision": "2025-11-25"}))
    review.answer = "no"
    review.run()
    assert "* It speaks MCP 2026-07-28." in review.said


def test_a_server_tool_s_name_is_shown_as_printable_ascii(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.answer = "no"
    review.server.tools[0] = {**tool_named("list_notes"), "name": "list_nötes"}
    review.write(
        HTTP_FILE.replace(
            'name = "list_notes"\n', 'name = "list_notes"\nserver_tool = "list_nötes"\n'
        )
    )
    review.run()
    assert "  Server tool: list_n\\xf6tes." in review.said


CONFIRM_LINE = (
    "  notes may ask you to confirm a call. Lamplighter puts its question to"
    " you, and your yes answers MADE_UP_ONCE to made_up_choice. A no sends"
    " nothing."
)


def test_a_server_that_may_ask_says_what_your_yes_answers(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.write(with_confirm())
    review.answer = "no"
    review.run()
    said = review.said
    assert said[said.index("* It speaks MCP 2026-07-28.") + 1] == CONFIRM_LINE


def test_a_changed_confirm_word_is_marked_and_holds_the_server_back(
    tmp_path: Path,
) -> None:
    review = Review(tmp_path)
    review.write(with_confirm())
    assert review.run() == 0
    started = read_connector(str(review.own), str(review.store), "notes", review.limits)
    assert isinstance(started, ConnectorServer), started
    assert started.confirm == ConfirmRule(field="made_up_choice", yes="MADE_UP_ONCE")
    review.write(with_confirm().replace('"MADE_UP_ONCE"', '"MADE_UP_TWICE"'))
    assert read_connector(
        str(review.own), str(review.store), "notes", review.limits
    ) == (
        "notes is held back until you review it in the app, under Connections, or with"
        " lamplighter connectors review notes"
    )
    review.answer = "no"
    review.run()
    assert '* server.confirm.yes = "MADE_UP_TWICE"' in review.said
    assert '  server.confirm.field = "made_up_choice"' in review.said


def test_a_server_that_may_not_ask_says_nothing_of_it(tmp_path: Path) -> None:
    review = Review(tmp_path)
    review.answer = "no"
    review.run()
    assert not any("confirm" in line for line in review.said)


def test_an_older_server_s_confirm_table_is_said_to_do_nothing(
    tmp_path: Path,
) -> None:
    text = with_confirm()
    mapping = read_mapping("notes", text.encode(), limits(tmp_path))
    assert isinstance(mapping, MappingFile), mapping
    record = approved(mapping, TOOLS)
    assert isinstance(record, ConnectorServer), record
    live = LiveTools("2025-11-25", list(TOOLS.values()))
    lines = review_lines(mapping, record, text.encode(), None, live, TOOLS)
    at = lines.index("* It speaks MCP 2025-11-25.")
    assert lines[at + 1 : at + 3] == [
        CONFIRM_LINE,
        f"  ! It speaks an older MCP than {MODERN}, where it cannot ask this way,"
        " so the table does nothing.",
    ]


ADDED_ROW = (
    '\n[[tool]]\nname = "list_again"\nserver_tool = "list_notes"\n'
    'class = "read"\nseen_by_others = false\n'
)


def test_a_row_new_since_the_copy_is_named_and_saved_off(tmp_path: Path) -> None:
    review = Review(tmp_path)
    assert review.run() == 0
    assert not switches_path(str(review.store), "notes").exists()
    review.write(HTTP_FILE + ADDED_ROW)
    assert review.run() == 0
    assert (
        "New since the copy you approved, so saved off until you switch it on"
        " in the Mac app: notes__list_again."
    ) in review.said
    assert read_answers(str(review.store), "notes") == {"notes__list_again": "never"}


def test_switches_that_do_not_read_leave_the_old_copy(tmp_path: Path) -> None:
    review = Review(tmp_path)
    assert review.run() == 0
    before = review.copy().read_bytes()
    switches_path(str(review.store), "notes").write_bytes(b"cut")
    review.write(HTTP_FILE + ADDED_ROW)
    assert review.run() == 1
    assert review.said[-1] == (
        "notes: which of its tools are switched off could not be read."
        " Nothing was approved."
    )
    assert review.copy().read_bytes() == before
