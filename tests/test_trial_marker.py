"""The `safety` session's marker: its URL, the Keychain, the reports, the search."""

import json
import socket
from collections.abc import Sequence
from pathlib import Path

from lamplighter.adapters.heartbeat_ping import has_ping_form
from lamplighter.app.launchd import Ran
from scripts.trial.macos import Run
from scripts.trial.marker import (
    files_holding,
    marker_url,
    markers_left,
    ping_item_there,
)

MARKER = "0f9e8d7c-6b5a-4f3e-8d2c-1b0a9f8e7d6c"


def test_the_marker_url_has_the_form_the_trial_takes() -> None:
    url = marker_url(MARKER)
    assert has_ping_form(url)
    assert url.name == "heartbeat"
    assert url.reveal() == f"https://hc-ping.com/{MARKER}"


def test_the_keychain_is_asked_for_the_item_and_never_its_value() -> None:
    asked: list[list[str]] = []

    def answering(status: int) -> Run:
        def run(line: Sequence[str], _seconds: float) -> Ran:
            asked.append(list(line))
            return Ran(status, "")

        return run

    assert ping_item_there(answering(0), "lamplighter-trial") is True
    assert ping_item_there(answering(44), "lamplighter-trial") is False
    assert ping_item_there(answering(51), "lamplighter-trial") is None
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


def test_a_marker_added_and_never_taken_away_is_left(tmp_path: Path) -> None:
    _write(
        tmp_path / "safety-20261201T000000Z.json",
        {"kind": "marker", "marker": "m1"},
        {"stopped": True},
    )
    _write(
        tmp_path / "safety-20261202T000000Z.json",
        {"kind": "marker_removed", "marker": "m1"},
        {"kind": "marker", "marker": "m2"},
        {"kind": "marker_removed", "marker": "m2"},
        {"kind": "marker", "marker": "m3"},
    )
    _write(tmp_path / "kills-20261203T000000Z.json", {"kind": "marker", "marker": "m4"})
    assert markers_left(tmp_path) == ["m3"]
    assert markers_left(tmp_path / "none") == []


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
