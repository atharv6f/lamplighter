"""The daily report's line for each connector server that needs you now."""

import asyncio
import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from lamplighter.adapters.broker.item import item_name
from lamplighter.adapters.github_account import TokenOwner
from lamplighter.app.connector_approval import copy_path
from lamplighter.app.connector_commands import sign_in_command
from lamplighter.app.connector_file import mapping_path
from lamplighter.app.connector_states import ENDS_SOON, states_needing_you
from tests.fake_clock import START
from tests.test_connector_commands import (
    JO,
    STATIC_FILE,
    TYPED,
    Commands,
    changed_a_tool,
    reviewed,
)
from tests.test_connector_file import HTTP_FILE, limits, stdio_file
from tests.test_connector_review import Review

# A typed token of 2026-12-31 lasts to the start of the next day in UTC.
TYPED_ENDS = datetime(2027, 1, 1, tzinfo=UTC)


def states(commands: Commands, now_after: timedelta = timedelta()) -> list[str]:
    parts = commands.parts()
    return asyncio.run(
        states_needing_you(
            parts.own_dir,
            parts.store_dir,
            parts.limits,
            parts.broker,
            START + now_after,
        )
    )


def test_a_reviewed_server_signed_in_for_long_needs_nothing(tmp_path: Path) -> None:
    assert states(reviewed(tmp_path)) == []


def test_a_server_not_reviewed_is_held_back(tmp_path: Path) -> None:
    assert states(Commands(tmp_path)) == [
        "notes is held back until you review it in the app, under Connections, or with"
        " lamplighter connectors review notes"
    ]


def test_a_file_that_does_not_read_is_held_back_with_its_line(tmp_path: Path) -> None:
    commands = reviewed(tmp_path)
    folder = mapping_path(str(commands.own), "notes").parent
    (folder / "calendar.toml").write_text("not a mapping file")
    assert states(commands) == [
        "calendar: held back: connectors/calendar.toml: the file: it is not TOML"
        " (TOMLDecodeError)."
    ]


def test_a_server_that_changed_a_tool_needs_you(tmp_path: Path) -> None:
    commands = reviewed(tmp_path)
    changed_a_tool(commands)
    assert states(commands) == [
        "notes changed its tools since you approved them. Review it"
        " in the app, under Connections, or with lamplighter connectors review notes"
    ]


def test_a_reviewed_server_with_no_sign_in_needs_one(tmp_path: Path) -> None:
    commands = reviewed(tmp_path)
    commands.secrets.saved.pop(item_name("notes"))
    assert states(commands) == [
        "notes needs a sign-in: lamplighter connectors sign-in notes"
    ]


def test_a_sign_in_that_cannot_be_read_is_said(tmp_path: Path) -> None:
    commands = reviewed(tmp_path)
    commands.secrets.unreadable = {item_name("notes")}
    commands.secrets.failing_kind = "unavailable"
    assert states(commands) == ["notes: sign-in not read: The made-up store is locked."]


def typed_until_new_year(tmp_path: Path) -> Commands:
    """A reviewed server whose typed token lasts to the end of 2026-12-31 in UTC."""
    review = Review(tmp_path)
    review.write(STATIC_FILE)
    commands = Commands(tmp_path, STATIC_FILE)
    commands.owner = TokenOwner(JO, date(2026, 12, 31))
    commands.notes.token = TYPED
    assert asyncio.run(sign_in_command("notes", False, commands.parts())) == 0
    assert review.run() == 0
    return commands


def test_a_sign_in_is_said_once_it_ends_within_a_week(tmp_path: Path) -> None:
    commands = typed_until_new_year(tmp_path)
    left = TYPED_ENDS - START
    assert states(commands, left - ENDS_SOON - timedelta(seconds=1)) == []
    assert states(commands, left - ENDS_SOON) == [
        "notes: sign-in ends 2026-12-31: lamplighter connectors sign-in notes"
    ]
    assert states(commands, left) == [
        "notes: sign-in ended 2026-12-31: lamplighter connectors sign-in notes"
    ]


def test_a_server_with_no_sign_in_needs_none(tmp_path: Path) -> None:
    commands = reviewed(tmp_path)
    # Only the bench's made-up server may have no sign-in. Its rows are the
    # notes file's, so the copy of that review holds their definitions.
    bench = limits(tmp_path)
    Path(bench.bench_python).write_bytes(b"made-up python")
    server = stdio_file(tmp_path, 'kind = "none"').replace(
        f'command = ["{tmp_path / "made-up-server"}", "--made-up"]',
        f'command = ["{bench.bench_python}", "{bench.bench_server}"]',
    )
    text = server[: server.index("[[tool]]")] + HTTP_FILE[HTTP_FILE.index("[[set]]") :]
    commands.write(text)
    path = copy_path(str(commands.store), "notes")
    copy = json.loads(path.read_text())
    copy["file_text"] = text
    copy["file_sha256"] = hashlib.sha256(text.encode()).hexdigest()
    path.write_text(json.dumps(copy))
    assert states(commands) == []


def test_a_name_that_is_not_a_server_s_is_never_read(tmp_path: Path) -> None:
    commands = reviewed(tmp_path)
    folder = mapping_path(str(commands.own), "notes").parent
    (folder / "Bad Name.toml").write_text(HTTP_FILE)
    assert states(commands) == []
