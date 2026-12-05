"""The `safety` session's marker: its URL, the Keychain, the reports, the search."""

import json
import socket
import time
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lamplighter.adapters.heartbeat_ping import has_ping_form
from lamplighter.app.launchd import Ran
from scripts.trial.macos import Run
from scripts.trial.marker import (
    Left,
    PingItem,
    files_holding,
    marker_url,
    markers_left,
    ping_item,
    written_for,
)

MARKER = "0f9e8d7c-6b5a-4f3e-8d2c-1b0a9f8e7d6c"


def test_the_marker_url_has_the_form_the_trial_takes() -> None:
    url = marker_url(MARKER)
    assert has_ping_form(url)
    assert url.name == "heartbeat"
    assert url.reveal() == f"https://hc-ping.com/{MARKER}"


# The attributes `security` prints for an item, with no value.
ATTRIBUTES = """keychain: "/Users/made-up/Library/Keychains/login.keychain-db"
class: "genp"
attributes:
    "acct"<blob>="heartbeat"
    "cdat"<timedate>=0x32303236313230313030303030305A00  "20261201000000Z\\000"
    "mdat"<timedate>=0x32303236313230353132303030305A00  "20261205120000Z\\000"
    "svce"<blob>="lamplighter-trial"
"""
CHANGED = datetime(2026, 12, 5, 12, 0, 0, tzinfo=UTC)


@pytest.fixture
def away_from_utc() -> Iterator[None]:
    """Run a test with the local zone away from UTC, then put it back."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("TZ", "America/New_York")
        time.tzset()
        yield
    time.tzset()


# `security` prints the time in UTC, whatever zone the Mac is in.
@pytest.mark.usefixtures("away_from_utc")
def test_the_keychain_is_asked_for_the_item_and_never_its_value() -> None:
    asked: list[list[str]] = []

    def answering(status: int, output: str = "") -> Run:
        def run(line: Sequence[str], _seconds: float) -> Ran:
            asked.append(list(line))
            return Ran(status, output)

        return run

    service = "lamplighter-trial"
    assert ping_item(answering(0, ATTRIBUTES), service) == PingItem(True, CHANGED)
    assert ping_item(answering(0, "attributes:\n"), service) == PingItem(True, None)
    assert ping_item(answering(44), service) == PingItem(False, None)
    assert ping_item(answering(51), service) == PingItem(None, None)
    assert asked[0] == [
        "security",
        "find-generic-password",
        "-s",
        "lamplighter-trial",
        "-a",
        "heartbeat",
    ]
    assert not any({"-w", "-g"} & set(line) for line in asked)


def _write(path: Path, *lines: dict[str, object]) -> None:
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))


AT = "2026-12-05T11:59:59.400000+00:00"


def test_a_marker_added_and_never_cleared_is_left(tmp_path: Path) -> None:
    _write(
        tmp_path / "safety-20261201T000000Z.json",
        {"kind": "marker", "marker": "m1", "at": AT},
        {"stopped": True},
    )
    _write(
        tmp_path / "safety-20261202T000000Z.json",
        {"kind": "marker_cleared", "marker": "m1"},
        {"kind": "marker", "marker": "m2", "at": AT},
        {"kind": "marker_cleared", "marker": "m2"},
        {"kind": "marker", "marker": "m3", "at": AT},
    )
    _write(
        tmp_path / "kills-20261203T000000Z.json",
        {"kind": "marker", "marker": "m4", "at": AT},
    )
    assert markers_left(tmp_path) == [Left("m3", datetime.fromisoformat(AT))]
    assert markers_left(tmp_path / "none") == []


def test_an_item_is_the_markers_only_when_written_just_after_its_line() -> None:
    left = Left("m1", datetime.fromisoformat(AT))

    def written_at(text: str | None) -> bool:
        changed = None if text is None else datetime.fromisoformat(text)
        return written_for(PingItem(True, changed), left)

    # The Keychain keeps whole seconds, so the line's own second counts.
    assert written_at("2026-12-05T11:59:59+00:00")
    assert written_at("2026-12-05T12:01:59+00:00")
    assert not written_at("2026-12-05T12:02:00+00:00")
    assert not written_at("2026-12-05T11:59:58+00:00")
    assert not written_at(None)


def test_every_plain_file_holding_the_marker_is_found(short_tmp: Path) -> None:
    (short_tmp / "a" / "b").mkdir(parents=True)
    (short_tmp / "a" / "b" / "deep.log").write_bytes(b"x" + MARKER.encode() + b"y")
    (short_tmp / "top.db").write_bytes(MARKER.encode())
    (short_tmp / "clean.log").write_bytes(b"nothing")
    (short_tmp / "link").symlink_to(short_tmp / "top.db")
    held = socket.socket(socket.AF_UNIX)
    try:
        held.bind(str(short_tmp / "s.sock"))
        assert files_holding(short_tmp, MARKER) == ["a/b/deep.log", "top.db"]
    finally:
        held.close()
