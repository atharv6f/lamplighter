"""Your connectors built again while the process runs, for the runs that start then."""

import asyncio
import hashlib
import re
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from lamplighter.adapters import FakePlaceNames, FakeSecrets, SystemClock
from lamplighter.adapters.broker.item import StaticItem, encoded, item_name
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.mcp.server_link import ServerLink
from lamplighter.adapters.repo_listing import LIST_REPOSITORIES
from lamplighter.app import main
from lamplighter.app.chat import Tooling
from lamplighter.app.config import Config
from lamplighter.app.connector_approval import copy_path
from lamplighter.app.connector_file import mapping_path
from lamplighter.app.connector_servers import ReadyServers
from lamplighter.app.current_compensator import CurrentCompensator
from lamplighter.app.current_place_names import CurrentPlaceNames
from lamplighter.app.main import GITHUB_SERVER, ProcessConnectors
from lamplighter.ports import (
    Compensated,
    Compensator,
    ConnectorServer,
    Failure,
    HttpServer,
    JsonObject,
    PlaceNamed,
    PlaceNames,
    Secret,
)
from tests.stub_tools import StubTools
from tests.test_chat_connectors import with_folders
from tests.test_connector_approval import TOOLS, approved, copy_text, mapping
from tests.test_connector_file import HTTP_FILE, URL
from tests.tooling_kit import tooling_for

HELD_BACK = (
    "notes is held back until you review it in the app, under Connections, or with"
    " lamplighter connectors review notes"
)


def joined(connectors: ProcessConnectors, config: Config) -> Tooling:
    plain = tooling_for(config, StubTools(SystemClock()))(InMemoryBlobStore(10))
    return connectors.joined(config, InMemoryBlobStore(10), plain)


async def closed(tooling: Tooling) -> None:
    await tooling.connectors.close()


def notes_tools(tooling: Tooling) -> list[str]:
    return [
        entry.spec.name
        for entry in tooling.tools.list_tools()
        if entry.spec.name.startswith("notes__")
    ]


@pytest.fixture
def done(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Count each link closed or killed, and each client closed."""
    happened: list[str] = []

    async def link_closed(link: ServerLink) -> None:
        happened.append("link closed")

    async def client_closed(client: httpx.AsyncClient) -> None:
        happened.append("client closed")

    def killed(link: ServerLink) -> None:
        happened.append("killed")

    monkeypatch.setattr(ServerLink, "close", link_closed)
    monkeypatch.setattr(ServerLink, "kill_now", killed)
    monkeypatch.setattr(httpx.AsyncClient, "aclose", client_closed)
    return happened


def test_tools_built_after_a_swap_hold_the_folder_as_it_is_then(
    tmp_path: Path, done: list[str]
) -> None:
    config = with_folders(tmp_path, copy_text())
    connectors = ProcessConnectors(FakeSecrets({}), lambda secret: None)
    before = joined(connectors, config)
    assert notes_tools(before) == ["notes__add_note", "notes__list_notes"]
    # Your approval is taken away, so the server is held back now.
    copy_path(config.store.dir, "notes").unlink()
    swapped = asyncio.run(connectors.swap())
    assert connectors.swaps() == 1
    assert swapped is not None and swapped.left_out == (HELD_BACK,)
    after = joined(connectors, config)
    assert (notes_tools(after), after.connectors.left_out) == ([], (HELD_BACK,))
    # The old links are closed at the swap, and their client kept for a run
    # that may still call one. Tools built before keep what they were given.
    assert done == ["link closed"]
    assert notes_tools(before) == ["notes__add_note", "notes__list_notes"]


def test_a_server_approved_while_the_process_runs_joins_the_next_tools(
    tmp_path: Path, done: list[str]
) -> None:
    config = with_folders(tmp_path, None)
    connectors = ProcessConnectors(FakeSecrets({}), lambda secret: None)
    assert notes_tools(joined(connectors, config)) == []
    copy_path(config.store.dir, "notes").parent.mkdir(parents=True)
    copy_path(config.store.dir, "notes").write_bytes(copy_text())
    swapped = asyncio.run(connectors.swap())
    assert swapped is not None and swapped.left_out == ()
    after = joined(connectors, config)
    assert notes_tools(after) == ["notes__add_note", "notes__list_notes"]
    assert after.connectors.compensator is not None
    assert done == []


def test_the_first_tools_close_every_generation_once_and_any_kill_kills_all(
    tmp_path: Path, done: list[str]
) -> None:
    config = with_folders(tmp_path, copy_text())
    connectors = ProcessConnectors(FakeSecrets({}), lambda secret: None)
    first = joined(connectors, config)
    asyncio.run(connectors.swap())
    later = joined(connectors, config)
    done.clear()
    later.connectors.kill()
    assert done == ["killed", "killed"]
    done.clear()
    asyncio.run(closed(later))
    assert done == []
    asyncio.run(closed(first))
    assert done == ["link closed", "client closed", "link closed", "client closed"]


def test_a_swap_before_any_tools_builds_nothing(tmp_path: Path) -> None:
    connectors = ProcessConnectors(FakeSecrets({}), lambda secret: None)
    assert asyncio.run(connectors.swap()) is None
    assert connectors.swaps() == 0
    del tmp_path


def test_an_undo_after_a_swap_goes_over_the_connectors_of_now(
    tmp_path: Path, done: list[str]
) -> None:
    config = with_folders(tmp_path, copy_text())
    connectors = ProcessConnectors(FakeSecrets({}), lambda secret: None)
    before = joined(connectors, config)
    asyncio.run(connectors.swap())
    after = joined(connectors, config)
    # One undo for every generation: it asks the connectors of now.
    assert before.connectors.compensator is after.connectors.compensator
    assert before.connectors.place_names is not None
    assert before.connectors.place_names is after.connectors.place_names
    del done


class _Answering:
    def __init__(self) -> None:
        self.recipes: list[JsonObject] = []

    async def compensate(self, recipe: JsonObject) -> Compensated | Failure:
        self.recipes.append(recipe)
        return Compensated(is_error=False, text="Made-up answer.")


def test_the_current_compensator_asks_the_one_of_now_or_sends_nothing() -> None:
    now: list[Compensator | None] = [None]
    current = CurrentCompensator(lambda: now[0])
    recipe: JsonObject = {"kind": "compensate", "server": "notes"}
    found = asyncio.run(current.compensate(recipe))
    assert isinstance(found, Failure)
    assert (found.kind, found.effect) == ("denied", "none")
    answering = _Answering()
    now[0] = answering
    assert asyncio.run(current.compensate(recipe)) == Compensated(
        is_error=False, text="Made-up answer."
    )
    assert answering.recipes == [recipe]


def test_the_current_names_of_places_are_asked_of_the_connectors_of_now() -> None:
    now: list[PlaceNames | None] = [None]
    current = CurrentPlaceNames(lambda: now[0])
    sent: JsonObject = {"channel": "C1"}
    assert asyncio.run(current.name_of("post", sent)) is None
    now[0] = FakePlaceNames({"post": "channel"}, {"C1": "#launch"})
    assert asyncio.run(current.name_of("post", sent)) == PlaceNamed("C1", "#launch")


# Your GitHub connection as the Connections page leaves it: the notes server's
# file under GitHub's name, signed in with a token you typed.
GITHUB_FILE = re.sub(
    r'\[server\.sign_in\].*?\n\n', '[server.sign_in]\nkind = "static"\n\n', HTTP_FILE,
    count=1, flags=re.DOTALL,
).replace('name = "notes"', 'name = "github"').replace(URL, GITHUB_SERVER)  # fmt: skip


def with_github(tmp_path: Path) -> Config:
    config = with_folders(tmp_path, None)
    path = mapping_path(config.context.own_dir, "github")
    path.write_text(GITHUB_FILE)
    copy = copy_path(config.store.dir, "github")
    copy.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(GITHUB_FILE.encode()).hexdigest()
    copy.write_bytes(
        copy_text(server="github", file_text=GITHUB_FILE, file_sha256=digest)
    )
    return config


def test_the_github_token_is_the_one_its_connection_signs_in_with(
    tmp_path: Path,
) -> None:
    token = Secret("github", "made-up-token")
    typed = StaticItem({"url": GITHUB_SERVER}, token, None, "2026-12-01T09:00:00Z")
    item = encoded("github", typed)
    assert isinstance(item, Secret)
    heard: list[str] = []
    connectors = ProcessConnectors(
        FakeSecrets({item_name("github"): item.reveal()}),
        lambda secret: heard.append(secret.reveal()),
    )
    # Asked before any tools were built, as when a list is the first thing.
    given = asyncio.run(connectors.github(with_github(tmp_path)).token_for("github"))
    assert isinstance(given, Secret) and given.reveal() == "made-up-token"
    # The scrub knew it before anyone could send it.
    assert "made-up-token" in heard


def test_with_no_github_connection_there_is_no_token(tmp_path: Path) -> None:
    connectors = ProcessConnectors(FakeSecrets({}), lambda secret: None)
    # Another connector is there, which gives nothing of GitHub's.
    config = with_folders(tmp_path, copy_text())
    token = asyncio.run(connectors.github(config).token_for(None))
    assert isinstance(token, Failure) and token.kind == "needs_user"
    assert token.message == "Connect GitHub on the Connections page first."


@pytest.mark.parametrize(
    ("url", "listed"),
    [(GITHUB_SERVER, True), ("https://made-up.example.com/mcp", False)],
)
def test_only_github_s_own_server_has_its_repositories_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, url: str, listed: bool
) -> None:
    # The list is asked of GitHub with the server's token, so a server of
    # yours under the same name must not have its token sent there.
    notes = approved(mapping(tmp_path), TOOLS)
    assert isinstance(notes, ConnectorServer)
    server = replace(notes, name="github", transport=HttpServer("http", url))

    def ready(*given: object) -> ReadyServers:
        return ReadyServers((server,), ())

    monkeypatch.setattr(main, "ready_servers", ready)
    config = with_folders(tmp_path, None)
    connectors = ProcessConnectors(FakeSecrets({}), lambda secret: None)
    names = [entry.spec.name for entry in joined(connectors, config).tools.list_tools()]
    assert (f"github__{LIST_REPOSITORIES}" in names) is listed
