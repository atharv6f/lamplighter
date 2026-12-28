"""The `connectors` commands from the command line, built on made-up settings."""

import asyncio
import dataclasses
import io
import json
import os
from pathlib import Path

import httpx
import pytest

from lamplighter.adapters import FakeSecrets
from lamplighter.adapters.broker import SignInWritten
from lamplighter.adapters.broker.item import bound_values, encoded, item_name
from lamplighter.adapters.redacting import Redaction
from lamplighter.app import main as main_module
from lamplighter.app.config import load_config
from lamplighter.app.connector_file import MappingFile, mapping_path, read_mapping
from lamplighter.app.connector_offers import FILES
from lamplighter.app.json_line import step_line
from lamplighter.app.main import (
    GMAIL_SERVER,
    connector_parts,
    connector_wall,
    is_google_s,
    main,
    piped_parts,
    review_parts,
    typed_client,
)
from lamplighter.ports import (
    ConnectorServer,
    HttpServer,
    NoSignIn,
    OAuthSignIn,
    Secret,
    StaticSignIn,
)
from tests.broker_world import oauth_item
from tests.config_kit import settings_file
from tests.test_connector_file import HTTP_FILE, limits
from tests.test_prompt_stop import typed_yes_after_ctrl_c


def with_notes(tmp_path: Path) -> Path:
    """Write the settings, with one mapping file in your own folder."""
    settings = settings_file(tmp_path)
    path = mapping_path(str(tmp_path / "own"), "notes")
    path.parent.mkdir(parents=True)
    path.write_text(HTTP_FILE)
    return settings


def test_the_list_reads_your_folder_and_the_keychain(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = with_notes(tmp_path)
    assert main(["--config", str(settings), "connectors", "list"], FakeSecrets({})) == 0
    assert capsys.readouterr().out == (
        "notes: not reviewed, no sign-in; 1 sets, 2 rows\n"
    )


def test_a_server_with_no_file_is_named(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = with_notes(tmp_path)
    for action in ("sign-in", "review"):
        command = ["--config", str(settings), "connectors", action, "calendar"]
        assert main(command, FakeSecrets({})) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "There is no connectors/calendar.toml in your folder."
    assert lines[1].startswith("There is no connectors/calendar.toml in your folder.")
    # A removed server's sign-in can still be signed out of.
    command = ["--config", str(settings), "connectors", "sign-out", "calendar"]
    assert main(command, FakeSecrets({})) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "There is no connectors/calendar.toml in your folder."
    assert lines[-1] == "Signed out of calendar."


def test_the_broker_hears_of_every_secret_it_reads(tmp_path: Path) -> None:
    # The scrub knows a saved sign-in's tokens once the broker reads them.
    config = load_config(with_notes(tmp_path))
    mapping = read_mapping("notes", HTTP_FILE.encode(), limits(tmp_path))
    assert isinstance(mapping, MappingFile)
    bound = bound_values(mapping.sign_in, mapping.transport)
    value = encoded("notes", oauth_item(bound=bound))
    assert isinstance(value, Secret)
    secrets = FakeSecrets({item_name("notes"): value.reveal()})
    redaction = Redaction((), lambda store, name: None)

    async def scenario() -> None:
        async with httpx.AsyncClient() as http:
            parts = connector_parts(config, http, secrets, redaction)
            await parts.broker.saved_sign_in("notes")

    asyncio.run(scenario())
    assert redaction.has_hit(b"made-up-refresh-0")


def test_the_commands_tell_the_scrub_of_every_secret_typed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = load_config(with_notes(tmp_path))
    redaction = Redaction((), lambda store, name: None)

    def typed(prompt: str) -> str:
        return "made-up-client"

    def hidden(prompt: str) -> str:
        return "made-up-client-secret-1"

    monkeypatch.setattr("builtins.input", typed)
    monkeypatch.setattr(main_module.getpass, "getpass", hidden)

    async def scenario() -> None:
        async with httpx.AsyncClient() as http:
            parts = connector_parts(config, http, FakeSecrets({}), redaction)
            parts.on_new_secret(Secret("typed", "made-up-typed-token-1"))
            parts.sign_in.typed_client(True)

    asyncio.run(scenario())
    assert redaction.has_hit(b"made-up-typed-token-1")
    assert redaction.has_hit(b"made-up-client-secret-1")


def test_a_file_that_does_not_read_keeps_a_shared_client_s_grant(
    tmp_path: Path,
) -> None:
    config = load_config(with_notes(tmp_path))
    mapping_path(str(tmp_path / "own"), "files").write_text("not toml [")
    mapping = read_mapping("notes", HTTP_FILE.encode(), limits(tmp_path))
    assert isinstance(mapping, MappingFile)
    value = encoded(
        "notes", oauth_item(bound=bound_values(mapping.sign_in, mapping.transport))
    )
    assert isinstance(value, Secret)
    secrets = FakeSecrets({item_name("notes"): value.reveal()})

    async def scenario() -> object:
        async with httpx.AsyncClient() as http:
            parts = connector_parts(config, http, secrets, Redaction((), print))
            return await parts.broker.sign_out("notes")

    written = asyncio.run(scenario())
    assert isinstance(written, SignInWritten) and written.note is not None
    assert written.note.startswith("The file of files does not read")


@pytest.mark.parametrize(
    "prompt", ["read_hidden", "review", "client id", "client secret"]
)
def test_a_ctrl_c_at_each_prompt_stops_the_command_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, prompt: str
) -> None:
    config = load_config(with_notes(tmp_path))

    def typed(prompt: str = "") -> str:
        return "made-up-client"

    # Only the prompt under test has the Ctrl-C.
    shown = typed if prompt == "client secret" else typed_yes_after_ctrl_c
    monkeypatch.setattr("builtins.input", shown)
    monkeypatch.setattr(main_module.getpass, "getpass", typed_yes_after_ctrl_c)
    acted_on: list[object] = []

    async def command() -> None:
        async with httpx.AsyncClient() as http:
            parts = connector_parts(config, http, FakeSecrets({}), Redaction((), print))
            if prompt == "read_hidden":
                acted_on.append(parts.read_hidden("Token: "))
            elif prompt == "review":
                acted_on.append(review_parts(parts).ask())
            else:
                with_secret = prompt == "client secret"
                acted_on.append(parts.sign_in.typed_client(with_secret))

    with pytest.raises(KeyboardInterrupt):
        asyncio.run(command())
    assert acted_on == []


def test_a_local_server_with_a_sign_in_runs_in_its_wall(tmp_path: Path) -> None:
    config = load_config(with_notes(tmp_path))
    wall = connector_wall(config, StaticSignIn("static"))
    words = wall("/usr/bin/true", str(tmp_path / "home"))
    assert words[0] == "/usr/bin/sandbox-exec" and words[-1] == "--"
    assert f"-DSTATE={os.path.realpath(config.store.dir)}" in words
    # Only the bench's made-up server has no sign-in, and it runs as the
    # bench runs it.
    assert connector_wall(config, NoSignIn("none"))("/x", "/y") == ()


def test_a_typed_client_s_secret_is_read_unshown() -> None:
    def typed(prompt: str) -> str:
        assert prompt == "Client id: "
        return " made-up-client \n"

    def hidden(prompt: str) -> str:
        assert prompt == "Client secret: "
        return "made-up-secret "

    told: list[Secret] = []
    client_id, secret = typed_client(True, told.append, typed, hidden)
    assert client_id == "made-up-client"
    assert secret is not None and secret.reveal() == "made-up-secret"
    assert told == [secret]
    assert typed_client(False, told.append, typed, hidden) == ("made-up-client", None)
    assert told == [secret]


def test_the_terminal_reads_a_client_s_secret_unshown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def typed(prompt: str) -> str:
        return "made-up-client"

    def hidden(prompt: str) -> str:
        return "made-up-secret"

    monkeypatch.setattr("builtins.input", typed)
    monkeypatch.setattr(main_module.getpass, "getpass", hidden)
    config = load_config(with_notes(tmp_path))

    async def read() -> tuple[str, Secret | None]:
        async with httpx.AsyncClient() as http:
            redaction = Redaction((), lambda store, name: None)
            parts = connector_parts(config, http, FakeSecrets({}), redaction)
            return parts.sign_in.typed_client(True)

    client_id, secret = asyncio.run(read())
    assert client_id == "made-up-client"
    assert secret is not None and secret.reveal() == "made-up-secret"


def test_the_app_s_sign_in_prints_one_json_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = with_notes(tmp_path)
    command = ["--config", str(settings), "connectors", "sign-in"]
    assert main([*command, "calendar", "--json"], FakeSecrets({})) == 1
    said = capsys.readouterr()
    assert json.loads(said.out) == {
        "ok": False,
        "reason": "no_such",
        "message": "There is no connectors/calendar.toml in your folder.",
    }
    assert said.out.count("\n") == 1
    assert said.err == "There is no connectors/calendar.toml in your folder.\n"
    mapping_path(str(tmp_path / "own"), "notes").write_text("v = 2\n")
    assert main([*command, "notes", "--json"], FakeSecrets({})) == 1
    found = json.loads(capsys.readouterr().out)
    assert (found["ok"], found["reason"]) == (False, "bad_request")


def test_a_step_s_line_gives_the_refusal_that_stopped_it() -> None:
    refusals = [("not_signed_in", "First."), ("not_saved", "Second.")]
    assert json.loads(step_line(1, refusals)) == {
        "ok": False,
        "reason": "not_signed_in",
        "message": "First.",
    }
    assert step_line(0, []) == '{"ok":true}\n'


def test_the_app_s_parts_say_to_the_log_and_read_what_is_piped(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("made-up-client\nmade-up-secret\n"))
    config = load_config(with_notes(tmp_path))
    told: list[Secret] = []

    async def read() -> tuple[str, Secret | None]:
        async with httpx.AsyncClient() as http:
            redaction = Redaction((), lambda store, name: None)
            parts = connector_parts(config, http, FakeSecrets({}), redaction)
            piped = piped_parts(dataclasses.replace(parts, on_new_secret=told.append))
            piped.say("A line for the log.")
            piped.sign_in.say("Another.")
            return piped.sign_in.typed_client(True)

    client_id, secret = asyncio.run(read())
    assert client_id == "made-up-client"
    assert secret is not None and secret.reveal() == "made-up-secret"
    assert told == [secret]
    said = capsys.readouterr()
    assert said.out == ""
    assert said.err == "A line for the log.\nAnother.\nClient id: \nClient secret: \n"


def test_only_google_s_own_gmail_is_asked_for_new_email(tmp_path: Path) -> None:
    shipped = (FILES / "gmail.toml").read_bytes()
    mapping = read_mapping("gmail", shipped, limits(tmp_path))
    assert isinstance(mapping, MappingFile)
    signs_in = mapping.sign_in
    assert isinstance(signs_in, OAuthSignIn)
    gmail = ConnectorServer(
        "x", "gmail", mapping.transport, signs_in, 60, (), (), {}, None
    )
    assert is_google_s(gmail, GMAIL_SERVER)
    elsewhere = HttpServer("http", "https://gmailmcp.example.com/mcp/v1self")
    other = dataclasses.replace(signs_in, issuer="https://accounts.example.com")
    for changed in (
        dataclasses.replace(gmail, name="gmail", transport=elsewhere),
        dataclasses.replace(gmail, name="gmail", sign_in=other),
        dataclasses.replace(gmail, name="gmail", sign_in=NoSignIn("none")),
    ):
        assert not is_google_s(changed, GMAIL_SERVER)
