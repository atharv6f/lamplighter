"""`loop try --draft`: your draft as a candidate of one change, and its try."""

import asyncio
import dataclasses
import hashlib
from pathlib import Path

import pytest

from lamplighter.app.active_config import NO_CONFIG
from lamplighter.app.config import load_config
from lamplighter.app.config_files import config_files
from lamplighter.app.config_record import config_record
from lamplighter.app.loop_draft import changed_surfaces, main_file, try_draft
from lamplighter.app.main import config_store, main
from lamplighter.ports import (
    CandidateRow,
    Failure,
    GatePassedMove,
    MoveRow,
    config_record_id,
)
from tests.config_kit import settings_file
from tests.test_loop_propose import NoPut
from tests.test_loop_try import Landing, NeverRead, Trying

TYPE = "made-up-type"
REASON = "Made-up reason for the change."


@pytest.fixture
def kit(tmp_path: Path) -> Trying:
    return Trying(tmp_path)


def drafted(kit: Trying, failure_type: str = TYPE, reason: str = REASON) -> int:
    kit.out.truncate(0)
    kit.out.seek(0)
    return asyncio.run(try_draft(kit.parts(), failure_type, reason))


def draft_id(kit: Trying) -> str:
    return config_record_id(config_record(load_config(kit.settings)))


def stored(kit: Trying) -> frozenset[str]:
    found = asyncio.run(config_store(str(kit.store)).ids())
    assert not isinstance(found, Failure)
    return frozenset(found)


def test_a_draft_of_one_change_is_stored_as_your_candidate_and_tried(
    kit: Trying,
) -> None:
    kit.set_setting("max_steps", 2)
    new = draft_id(kit)
    assert new not in stored(kit)
    assert drafted(kit) == 0, kit.said()
    assert new in stored(kit)
    row = next(
        r for r in kit.rows() if isinstance(r, CandidateRow) and r.body.candidate == new
    )
    body = row.body
    assert (body.parent, body.surface, body.target) == (kit.active, "settings", "run")
    active = asyncio.run(config_store(str(kit.store)).get(kit.active))
    assert not isinstance(active, Failure)
    old_text = config_files(active)["settings/run.json"]
    assert body.replaces_sha256 == hashlib.sha256(old_text.encode()).hexdigest()
    assert (body.failure_type, body.reason, body.cases) == (TYPE, REASON, ())
    assert (body.proposer.kind, body.proposer.micro_dollars) == ("you", 0)
    assert (row.by, body.from_outside, body.unmeasured) == ("command", False, False)
    out = kit.out.getvalue()
    assert out.startswith(
        f"Your draft is candidate {new[:12]}, a change to the settings run.\n"
    )
    last = kit.rows()[-1]
    assert isinstance(last, MoveRow) and isinstance(last.body, GatePassedMove)
    assert last.body.candidate == new


def test_a_draft_that_is_a_candidate_already_is_tried_as_it_is(kit: Trying) -> None:
    # The kit's candidate is the settings with one step a run.
    kit.set_setting("max_steps", 1)
    assert draft_id(kit) == kit.candidate
    rows = kit.rows()
    assert drafted(kit, "other-type", "Another reason.") == 0, kit.said()
    assert kit.rows()[: len(rows)] == rows
    assert [r.kind for r in kit.rows()[len(rows) :]] == ["move"]
    assert not kit.out.getvalue().startswith("Your draft is candidate")


def refused(kit: Trying, failure_type: str = TYPE) -> str:
    rows, ledger, configs = kit.rows(), kit.ledger(), stored(kit)
    kit.errors.truncate(0)
    kit.errors.seek(0)
    assert drafted(kit, failure_type) == 1
    assert (kit.rows(), kit.ledger(), stored(kit)) == (rows, ledger, configs)
    return kit.said()


def test_a_draft_of_two_changes_is_refused(kit: Trying) -> None:
    kit.set_setting("max_steps", 2)
    kit.set_setting("max_per_run", 9)
    assert refused(kit) == (
        "Your draft changes 2 things. Use lamplighter config use, or change"
        " one thing.\n"
    )


def test_a_draft_that_is_the_config_in_use_is_refused(kit: Trying) -> None:
    assert draft_id(kit) == kit.active
    assert refused(kit).startswith("Your draft changes 0 things.")


def test_a_draft_that_does_not_load_is_refused(kit: Trying) -> None:
    kit.set_setting("max_steps", 0)
    assert refused(kit).startswith("Your draft does not load: ")


def test_a_draft_with_no_config_in_use_is_refused(kit: Trying) -> None:
    kit.rollout = Landing()
    kit.set_setting("max_steps", 2)
    assert refused(kit) == f"{NO_CONFIG}\n"


def test_a_row_the_ledger_would_refuse_stores_nothing(kit: Trying) -> None:
    kit.set_setting("max_steps", 2)
    assert "failure type" in refused(kit, "Not A Type")


def test_each_file_is_its_surface_and_target() -> None:
    old = {
        "AGENTS.md": "a",
        "settings/run.json": "{}",
        "skills/read-first/SKILL.md": "s",
        "skills/read-first/notes.md": "n",
        "tools/read_file.md": "t",
    }
    assert changed_surfaces(old, old) == set()
    for name, change in (
        ("AGENTS.md", ("instructions", "AGENTS.md")),
        ("settings/run.json", ("settings", "run")),
        ("skills/read-first/notes.md", ("skill", "read-first")),
        ("tools/read_file.md", ("tool_description", "read_file")),
    ):
        assert changed_surfaces(old, {**old, name: "changed"}) == {change}
    new_skill = {**old, "skills/new-one/SKILL.md": "x"}
    assert changed_surfaces(old, new_skill) == {("skill", "new-one")}
    both = {**old, "skills/read-first/SKILL.md": "x", "skills/read-first/notes.md": "y"}
    assert changed_surfaces(old, both) == {("skill", "read-first")}


def test_each_surfaces_main_file_is_named_as_the_files_are() -> None:
    assert main_file("skill", "read-first") == "skills/read-first/SKILL.md"
    assert main_file("tool_description", "read_file") == "tools/read_file.md"
    assert main_file("instructions", "AGENTS.md") == "AGENTS.md"
    assert main_file("settings", "run") == "settings/run.json"


@pytest.mark.parametrize(
    "command",
    [
        ["loop", "try"],
        ["loop", "try", "a" * 8, "--draft", "--type", TYPE, "--reason", REASON],
        ["loop", "try", "--draft", "--type", TYPE],
        ["loop", "try", "a" * 8, "--type", TYPE],
    ],
)
def test_loop_try_takes_a_candidate_or_a_draft(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    command: list[str],
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    settings = str(settings_file(tmp_path))
    assert main(["--config", settings, *command], NeverRead()) == 1
    assert capsys.readouterr().err == (
        "Give a candidate's id, or --draft with --type and --reason, and not both.\n"
    )


def test_a_draft_the_store_cannot_keep_writes_no_row(kit: Trying) -> None:
    kit.set_setting("max_steps", 2)
    parts = dataclasses.replace(
        kit.parts(), configs=NoPut(config_store(str(kit.store)))
    )
    rows = kit.rows()
    assert asyncio.run(try_draft(parts, TYPE, REASON)) == 1
    assert kit.said() == "Full.\n"
    assert kit.rows() == rows
