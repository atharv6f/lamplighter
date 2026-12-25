"""The connectors' attention entries: a server held back, a sign-in ending."""

import os
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.app.connector_approval import copy_path
from lamplighter.app.connector_file import mapping_path
from lamplighter.app.link.connector_attention import (
    connectors_held_back,
    sign_ins_ending,
)
from lamplighter.ports import utc_text
from lamplighter.ports.owner_records import AttentionEntry
from tests.fake_clock import START
from tests.link.act_kit import run
from tests.link.test_connectors import Bench, made_bench, restarted
from tests.test_connector_approval import TOOLS
from tests.test_connector_file import HTTP_FILE


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    found = made_bench(tmp_path)
    found.approve()
    return found


def _held(bench: Bench) -> list[AttentionEntry]:
    found = run(connectors_held_back(bench.link.context))
    assert isinstance(found, tuple)
    return list(found)


def _ending(bench: Bench) -> list[AttentionEntry]:
    found = run(sign_ins_ending(bench.link.context))
    assert isinstance(found, tuple)
    return list(found)


def _touched(path: Path, days: int) -> None:
    moment = (START - timedelta(days=days)).timestamp()
    os.utime(path, (moment, moment))


def test_a_server_held_back_needs_you_since_its_newest_file(bench: Bench) -> None:
    # Ready, and then needing a sign-in, is not held back.
    assert _held(bench) == []
    bench.broker.ends["notes"] = START
    bench.parts.sign_ins.forget("notes")
    assert [each.state for each in bench.listed()] == ["sign_in_needed"]
    assert _held(bench) == []
    bench.review.write(HTTP_FILE + "\n# A line added.\n")
    own = mapping_path(str(bench.review.own), "notes")
    _touched(own, 2)
    _touched(copy_path(str(bench.review.store), "notes"), 5)
    [entry] = _held(bench)
    assert (entry.id, entry.kind, entry.connector) == (
        "connector_held_back:notes",
        "connector_held_back",
        "notes",
    )
    assert entry.since == utc_text(START - timedelta(days=2))
    assert entry.line.text.startswith("notes is held back")


def test_a_server_that_changed_a_tool_needs_you_since_it_was_read(
    bench: Bench,
) -> None:
    _touched(copy_path(str(bench.review.store), "notes"), 5)
    reworded = dict(TOOLS["list_notes"], description="Lists every note, now.")
    bench.review.server.tools = [reworded, TOOLS["create_note"], TOOLS["delete_note"]]
    # Nothing has read the server yet, so nothing is known to have changed.
    assert _held(bench) == []
    bench.got()
    [entry] = _held(bench)
    assert entry.since == utc_text(START)
    # A restart neither forgets it nor makes it newer.
    assert _held(restarted(bench)) == [entry]


@pytest.mark.parametrize(
    ("days", "said"),
    [(3, "ends at 2026-11-29T07:35:12.345Z"), (-1, "has ended")],
    ids=["within a week", "ended"],
)
def test_a_sign_in_ending_within_a_week_needs_you(
    bench: Bench, days: int, said: str
) -> None:
    end = START + timedelta(days=days)
    bench.broker.ends["notes"] = end
    [entry] = _ending(bench)
    assert (entry.id, entry.kind, entry.connector) == (
        "sign_in_ending:notes",
        "sign_in_ending",
        "notes",
    )
    assert entry.since == utc_text(end - timedelta(days=7))
    assert entry.due == utc_text(end)
    assert entry.line.text == f"The sign-in of notes {said}. Sign in again at the Mac."


def test_a_sign_in_ending_later_than_a_week_needs_nothing(bench: Bench) -> None:
    bench.broker.ends["notes"] = START + timedelta(days=7, seconds=1)
    assert _ending(bench) == []
