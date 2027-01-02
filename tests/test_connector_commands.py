"""The sign-in, sign-out, list and check commands, on a made-up service and server."""

import asyncio
import re
from collections.abc import Mapping
from dataclasses import replace
from datetime import date
from pathlib import Path

import httpx

from lamplighter.adapters.broker import OAuthBroker, ServerSignIn, SignInParts
from lamplighter.adapters.broker.item import (
    OAuthItem,
    StaticItem,
    decoded,
    encoded,
    item_name,
)
from lamplighter.adapters.github_account import TokenOwner
from lamplighter.adapters.mcp import ServerLink
from lamplighter.adapters.mcp_http import HttpTransport
from lamplighter.app.connector_changed import LiveRead, keep_changed
from lamplighter.app.connector_commands import (
    ConnectorParts,
    check_command,
    folder_servers,
    list_command,
    sign_in_command,
    sign_out_command,
)
from lamplighter.app.connector_file import MappingFile, mapping_path, read_mapping
from lamplighter.ports import (
    ConfirmRule,
    Failure,
    Secret,
    ServerTransport,
    SignedInAs,
    SignIn,
)
from tests.broker_world import FlakySecrets, oauth_item
from tests.fake_clock import START, FakeClock
from tests.test_broker_sign_in import CODE, Browser, Service
from tests.test_connector_approval import TOOLS
from tests.test_connector_file import HTTP_FILE, URL, limits
from tests.test_connector_review import Review
from tests.test_mcp_provider import NotesServer

ACCESS = "made-up-access-1"
JO = SignedInAs("4242", "jo-made-up", company=False)
TYPED = "made-up-typed-token"
STATIC_FILE = re.sub(
    r"\[server\.sign_in\].*?\n\n",
    '[server.sign_in]\nkind = "static"\n\n',
    HTTP_FILE,
    flags=re.DOTALL,
)


class Commands:
    """Your folder, the store, the made-up service and server, and what was said."""

    def __init__(self, tmp_path: Path, text: str = HTTP_FILE) -> None:
        self.tmp_path = tmp_path
        self.own = tmp_path / "own"
        self.store = tmp_path / "store"
        mapping_path(str(self.own), "notes").parent.mkdir(parents=True, exist_ok=True)
        self.store.mkdir(exist_ok=True)
        self.write(text)
        self.service = Service()
        self.notes = NotesServer(ACCESS)
        self.browser = Browser()
        self.secrets = FlakySecrets({})
        self.said: list[str] = []
        self.told: list[Secret] = []
        self.hidden = TYPED
        self.owner: TokenOwner | Failure | None = None
        self.asked_whose: list[str] = []

    def write(self, text: str) -> None:
        mapping_path(str(self.own), "notes").write_text(text)

    async def token_owner(
        self, transport: ServerTransport, token: Secret
    ) -> TokenOwner | Failure | None:
        del transport
        self.asked_whose.append(token.reveal())
        return self.owner

    async def network(self, sent: httpx.Request) -> httpx.Response:
        if sent.url.host == "mcp.example.invalid" and sent.url.path == "/mcp":
            return await self.notes(sent)
        return await self.service(sent)

    def link_for(
        self,
        server: str,
        transport: ServerTransport,
        sign_in: SignIn,
        hashes: Mapping[str, str],
        confirm: ConfirmRule | None,
    ) -> ServerLink:
        async def open_transport(token: Secret | None) -> HttpTransport:
            opened = HttpTransport(URL, httpx.MockTransport(self.notes))
            opened.use_token(token)
            return opened

        return ServerLink(
            server, hashes, open_transport, FakeClock(), print, "0", confirm
        )

    def parts(self) -> ConnectorParts:
        path = mapping_path(str(self.own), "notes")
        servers: dict[str, ServerSignIn] = {}
        if path.is_file():
            mapping = read_mapping("notes", path.read_bytes(), limits(self.tmp_path))
            assert isinstance(mapping, MappingFile), mapping
            servers["notes"] = ServerSignIn(mapping.transport, mapping.sign_in)
        http = httpx.AsyncClient(transport=httpx.MockTransport(self.network))
        clock = FakeClock()
        broker = OAuthBroker(
            servers,
            self.secrets,
            clock,
            http,
            str(self.store / "connectors"),
            lambda secret: None,
        )
        draws = iter(range(1, 1_000))
        sign_in = SignInParts(
            http=http,
            entropy=lambda size: bytes([next(draws)]) * size,
            clock=clock,
            say=self.said.append,
            open_url=self.browser,
            typed_client=lambda with_secret: (
                "made-up-client",
                Secret("connector_notes_client_secret", "made-up-secret"),
            ),
        )
        return ConnectorParts(
            own_dir=str(self.own),
            store_dir=str(self.store),
            limits=limits(self.tmp_path),
            broker=broker,
            sign_in=sign_in,
            link_for=self.link_for,
            read_hidden=lambda prompt: self.hidden,
            on_new_secret=self.told.append,
            token_owner=self.token_owner,
            clock=clock,
            say=self.said.append,
        )

    def saved(self) -> object:
        found = self.secrets.saved.get(item_name("notes"))
        return None if found is None else decoded("notes", found)


def test_a_browser_sign_in_is_saved_and_its_new_token_lists_the_tools(
    tmp_path: Path,
) -> None:
    commands = Commands(tmp_path)
    assert asyncio.run(sign_in_command("notes", False, commands.parts())) == 0
    assert commands.said[-1] == "Signed in to notes."
    item = commands.saved()
    assert isinstance(item, OAuthItem) and item.access_token is not None
    assert item.access_token.reveal() == ACCESS
    assert "tools/list" in commands.notes.methods
    assert commands.service.forms[0]["code"] == CODE


def test_a_new_sign_in_the_server_refuses_says_so(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    commands.notes.token = "made-up-other-token"
    assert asyncio.run(sign_in_command("notes", False, commands.parts())) == 1
    assert commands.said[-1] == "notes refused the new sign-in. Sign in again."


def test_a_sign_in_stopped_by_a_check_saves_nothing(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    commands.service.issuer_metadata["issuer"] = "https://x.invalid/\x1b[2J"
    assert asyncio.run(sign_in_command("notes", False, commands.parts())) == 1
    assert commands.said[-1].startswith("notes's issuer gives issuer ")
    assert "\x1b" not in commands.said[-1]
    assert commands.saved() is None
    assert commands.browser.opened == []


def test_a_typed_token_is_tried_then_saved_with_the_day_its_service_gives(
    tmp_path: Path,
) -> None:
    commands = Commands(tmp_path, STATIC_FILE)
    commands.notes.token = TYPED
    commands.owner = TokenOwner(JO, date(2026, 12, 31))
    assert asyncio.run(sign_in_command("notes", False, commands.parts())) == 0
    assert commands.said[-1] == "Signed in to notes."
    item = commands.saved()
    assert isinstance(item, StaticItem)
    assert item.token.reveal() == TYPED and item.expires_on == "2026-12-31"
    assert [secret.reveal() for secret in commands.told] == [TYPED]
    assert commands.asked_whose == [TYPED]
    assert item.who == JO


def test_a_typed_token_with_no_day_given_is_saved_without_one(tmp_path: Path) -> None:
    commands = Commands(tmp_path, STATIC_FILE)
    commands.notes.token = TYPED
    assert asyncio.run(sign_in_command("notes", False, commands.parts())) == 0
    item = commands.saved()
    assert isinstance(item, StaticItem) and item.expires_on is None


class OpenNotesServer(NotesServer):
    """A notes server that lists its tools to anyone, with a token or not."""

    async def __call__(self, sent: httpx.Request) -> httpx.Response:
        sent.headers["Authorization"] = f"Bearer {self.token}"
        return await super().__call__(sent)


def test_a_typed_token_that_cannot_be_tried_is_saved_and_said_so(
    tmp_path: Path,
) -> None:
    commands = Commands(tmp_path, STATIC_FILE)
    commands.notes = OpenNotesServer(TYPED)
    assert asyncio.run(sign_in_command("notes", False, commands.parts())) == 0
    assert commands.said[-2:] == [
        "notes lists its tools with no token too, so this one could not be"
        " tried. Its first call will show whether it works.",
        "Signed in to notes.",
    ]
    assert isinstance(commands.saved(), StaticItem)


def test_a_typed_token_that_was_tried_says_nothing_more(tmp_path: Path) -> None:
    commands = Commands(tmp_path, STATIC_FILE)
    commands.notes.token = TYPED
    assert asyncio.run(sign_in_command("notes", False, commands.parts())) == 0
    assert commands.said == ["Signed in to notes."]


def test_a_typed_sign_in_says_an_old_grant_still_holds(tmp_path: Path) -> None:
    commands = Commands(tmp_path, STATIC_FILE)
    commands.notes.token = TYPED
    elsewhere = oauth_item(bound={**oauth_item().bound, "issuer": "https://x.invalid"})
    value = encoded("notes", elsewhere)
    assert isinstance(value, Secret)
    commands.secrets.saved[item_name("notes")] = value
    assert asyncio.run(sign_in_command("notes", False, commands.parts())) == 0
    assert commands.said == [
        "The old sign-in of notes was made for another place in its file, so it"
        " was not revoked. It stays valid at its service until it expires.",
        "Signed in to notes.",
    ]


def test_a_typed_token_the_server_refuses_is_still_scanned_for(
    tmp_path: Path,
) -> None:
    # It was sent once, so a log line that held it is scrubbed.
    commands = Commands(tmp_path, STATIC_FILE)
    assert asyncio.run(sign_in_command("notes", False, commands.parts())) == 1
    assert [secret.reveal() for secret in commands.told] == [TYPED]


def test_a_typed_token_the_server_refuses_is_never_saved(tmp_path: Path) -> None:
    commands = Commands(tmp_path, STATIC_FILE)
    assert asyncio.run(sign_in_command("notes", False, commands.parts())) == 1
    assert commands.said[-1] == (
        "notes refused the new sign-in. Sign in again. Nothing was saved."
    )
    assert commands.saved() is None and commands.asked_whose == []


def test_a_typed_token_that_is_not_one_is_refused_before_any_call(
    tmp_path: Path,
) -> None:
    commands = Commands(tmp_path, STATIC_FILE)
    commands.hidden = "made up"
    assert asyncio.run(sign_in_command("notes", False, commands.parts())) == 1
    assert commands.said[-1] == (
        "The token for notes must be 1 to 1,000 printable ASCII characters, with"
        " no space."
    )
    assert commands.notes.methods == [] and commands.saved() is None


def test_a_server_with_no_file_is_named(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    assert asyncio.run(sign_in_command("calendar", False, commands.parts())) == 1
    assert commands.said[-1] == "There is no connectors/calendar.toml in your folder."
    assert asyncio.run(sign_out_command("../notes", commands.parts())) == 1
    assert commands.said[-1] == "../notes is not a server's name."


def test_a_sign_out_removes_the_sign_in_and_says_what_holds(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    asyncio.run(sign_in_command("notes", False, commands.parts()))
    assert asyncio.run(sign_out_command("notes", commands.parts())) == 0
    assert commands.said[-2:] == [
        "notes names no revocation endpoint, so its old sign-in stays valid there"
        " until it expires.",
        "Signed out of notes.",
    ]
    assert commands.saved() is None


def test_a_removed_server_s_sign_in_is_signed_out_with_nothing_sent(
    tmp_path: Path,
) -> None:
    commands = Commands(tmp_path)
    asyncio.run(sign_in_command("notes", False, commands.parts()))
    mapping_path(str(commands.own), "notes").unlink()
    sent = len(commands.service.fetched), len(commands.service.forms)
    assert asyncio.run(sign_out_command("notes", commands.parts())) == 0
    assert commands.said[-3:] == [
        "There is no connectors/notes.toml in your folder.",
        "No file of notes reads, so no sign-in of it was revoked. If one was"
        " saved, it is removed here but stays valid at its service until it"
        " expires or you remove the app's access there.",
        "Signed out of notes.",
    ]
    assert commands.saved() is None
    assert (len(commands.service.fetched), len(commands.service.forms)) == sent


def reviewed(tmp_path: Path) -> Commands:
    """Approve the notes file with the review command, then sign in."""
    review = Review(tmp_path)
    assert review.run() == 0
    commands = Commands(tmp_path)
    assert asyncio.run(sign_in_command("notes", False, commands.parts())) == 0
    return commands


def changed_a_tool(commands: Commands) -> None:
    """Leave what the app found when the approved server had reworded a tool."""
    reworded = dict(TOOLS["list_notes"], description="Lists every note, now.")
    used = {"list_notes": reworded}
    used |= {name: TOOLS[name] for name in ("create_note", "delete_note")}
    keep_changed(str(commands.store), "notes", LiveRead("r", used, START))


def test_the_list_says_a_server_changed_a_tool_until_it_is_reviewed(
    tmp_path: Path,
) -> None:
    commands = reviewed(tmp_path)
    ready = _listed(commands)
    assert ready.startswith("notes: ready, ")
    changed_a_tool(commands)
    held = (
        "notes: held back: notes changed its tools since you approved them. Review it"
        " in the app, under Connections, or with lamplighter connectors review notes, "
    )
    assert _listed(commands) == ready.replace("notes: ready, ", held)
    # A kill between an approval and its tidying leaves a read of the same tools.
    same = {name: TOOLS[name] for name in ("list_notes", "create_note", "delete_note")}
    keep_changed(str(commands.store), "notes", LiveRead("r", same, START))
    assert _listed(commands) == ready


def _listed(commands: Commands) -> str:
    commands.said = []
    assert asyncio.run(list_command(commands.parts())) == 0
    [line] = commands.said
    return line


def test_the_list_says_each_state(tmp_path: Path) -> None:
    commands = Commands(tmp_path / "before")
    assert asyncio.run(list_command(commands.parts())) == 0
    assert commands.said == ["notes: not reviewed, no sign-in; 1 sets, 2 rows"]
    commands = reviewed(tmp_path / "after")
    commands.said = []
    asyncio.run(list_command(commands.parts()))
    assert commands.said == ["notes: ready, signed in; 1 sets, 2 rows"]
    commands.write(HTTP_FILE + "\n")
    commands.said = []
    asyncio.run(list_command(commands.parts()))
    assert commands.said == [
        "notes: held back: notes is held back until you review it in the app, under"
        " Connections, or with lamplighter connectors review notes, signed in;"
        " 1 sets, 2 rows"
    ]


def test_the_list_says_an_approved_server_with_no_sign_in_needs_one(
    tmp_path: Path,
) -> None:
    commands = reviewed(tmp_path)
    assert asyncio.run(sign_out_command("notes", commands.parts())) == 0
    assert _listed(commands) == "notes: needs a sign-in; 1 sets, 2 rows"


def test_the_list_says_a_sign_in_that_could_not_be_read(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    commands.secrets.unreadable = {item_name("notes")}
    commands.secrets.failing_kind = "unavailable"
    asyncio.run(list_command(commands.parts()))
    assert commands.said == [
        "notes: not reviewed, sign-in not read: The made-up store is locked.; 1 sets,"
        " 2 rows"
    ]


def test_the_list_names_a_typed_token_s_end(tmp_path: Path) -> None:
    commands = Commands(tmp_path, STATIC_FILE)
    commands.owner = TokenOwner(JO, date(2026, 12, 31))
    commands.notes.token = TYPED
    asyncio.run(sign_in_command("notes", False, commands.parts()))
    commands.said = []
    asyncio.run(list_command(commands.parts()))
    assert commands.said == [
        "notes: not reviewed, sign-in ends 2026-12-31; 1 sets, 2 rows"
    ]


def test_the_check_says_ready_or_why_not(tmp_path: Path) -> None:
    commands = reviewed(tmp_path)
    commands.said = []
    assert asyncio.run(check_command(commands.parts())) == 0
    # The token from the sign-in lasts an hour, less than the day asked.
    assert commands.said == ["notes: ready. notes was refreshed."]
    commands.notes.tools = commands.notes.tools[:1]
    commands.said = []
    assert asyncio.run(check_command(commands.parts())) == 1
    assert commands.said == [
        "notes: notes changed its tools since you approved them, so it is held"
        " back until you review it in the app, under Connections, or with"
        " lamplighter connectors review notes."
    ]


def test_the_check_of_a_server_with_no_sign_in_says_so(tmp_path: Path) -> None:
    review = Review(tmp_path)
    assert review.run() == 0
    commands = Commands(tmp_path)
    assert asyncio.run(check_command(commands.parts())) == 1
    assert commands.said == [
        "notes: There is no saved sign-in of notes. Sign in in the app, under"
        " Connections, or with lamplighter connectors sign-in notes."
    ]


def test_the_folder_s_servers_are_read_for_the_broker(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    folder = mapping_path(str(commands.own), "notes").parent
    (folder / "calendar.toml").write_text("not a mapping file")
    (folder / "Bad Name.toml").write_text(HTTP_FILE)
    found = folder_servers(str(commands.own), limits(tmp_path))
    assert list(found.signed) == ["notes"]
    assert found.signed["notes"].transport.kind == "http"
    assert found.unread == ("calendar",)


def test_an_empty_folder_says_so(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    mapping_path(str(commands.own), "notes").unlink()
    assert asyncio.run(list_command(commands.parts())) == 0
    assert asyncio.run(check_command(commands.parts())) == 0
    assert commands.said == ["There are no files in your connectors folder."] * 2


def test_the_check_of_a_sign_in_that_ends_within_the_day_needs_you(
    tmp_path: Path,
) -> None:
    review = Review(tmp_path)
    assert review.run() == 0
    commands = Commands(tmp_path)
    commands.service.exchange["refresh_token_expires_in"] = 3_600
    assert asyncio.run(sign_in_command("notes", False, commands.parts())) == 0
    commands.said = []
    assert asyncio.run(check_command(commands.parts())) == 1
    assert commands.said[0].startswith("notes: The sign-in of notes ends on ")
    assert commands.said[0].endswith(
        "before it is needed. Sign in again in the app, under Connections, or with"
        " lamplighter connectors sign-in notes."
    )


def _refusals(commands: Commands, server: str = "notes") -> list[str]:
    parts = commands.parts()
    assert asyncio.run(sign_in_command(server, False, parts)) == 1
    # Each failure gives one fixed reason, with the line it said.
    assert [line for _, line in parts.refusals] == commands.said[-1:]
    return [reason for reason, _ in parts.refusals]


def test_each_failed_sign_in_says_its_reason_for_the_app(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    assert _refusals(commands, "calendar") == ["no_such"]
    commands.notes.token = "made-up-other-token"
    assert _refusals(commands) == ["not_signed_in"]
    commands.service.issuer_metadata["issuer"] = "https://x.invalid/"
    assert _refusals(commands) == ["not_signed_in"]


def test_a_sign_in_the_keychain_does_not_keep_says_so(tmp_path: Path) -> None:
    commands = Commands(tmp_path, STATIC_FILE)
    commands.notes.token = TYPED
    commands.secrets.failing_puts = 1
    assert _refusals(commands) == ["not_saved"]


def test_a_typed_token_that_is_not_one_is_a_bad_request(tmp_path: Path) -> None:
    commands = Commands(tmp_path, STATIC_FILE)
    commands.hidden = "made up"
    assert _refusals(commands) == ["bad_request"]
    commands.hidden = TYPED
    assert _refusals(commands) == ["not_signed_in"]


def test_a_second_sign_in_uses_the_client_kept_unless_asked_for_another(
    tmp_path: Path,
) -> None:
    commands = Commands(tmp_path)
    parts = commands.parts()
    asked: list[bool] = []

    def typed(with_secret: bool) -> tuple[str, Secret | None]:
        asked.append(with_secret)
        return f"made-up-client-{len(asked)}", Secret("client", "made-up-secret")

    parts = replace(parts, sign_in=replace(parts.sign_in, typed_client=typed))
    for ask_anew in (False, False, True):
        assert asyncio.run(sign_in_command("notes", ask_anew, parts)) == 0
    clients = [form["client_id"] for form in commands.service.forms]
    assert clients == ["made-up-client-1", "made-up-client-1", "made-up-client-2"]
