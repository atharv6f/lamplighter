"""`loop try --draft`: your draft as a candidate of one change, and its try."""

import asyncio
import dataclasses
import hashlib
from pathlib import Path

import pytest

from lamplighter.app.active_config import NO_CONFIG
from lamplighter.app.config import load_config
from lamplighter.app.config_files import changed_surfaces, config_files
from lamplighter.app.config_record import config_record
from lamplighter.app.loop_draft import (
    main_file,
    replaced_sha256,
    try_draft,
)
from lamplighter.app.main import config_store, main
from lamplighter.ports import (
    CandidateRow,
    Failure,
    GatePassedMove,
    MoveRow,
    config_record_id,
)
from tests.config_kit import SKILL, settings_file
from tests.rollout_kit import THIRD, candidate, gate_passed, override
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
    assert kit.out.getvalue().startswith(
        f"Your draft is candidate {kit.candidate[:12]}: its type and reason stand.\n"
    )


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


def test_a_draft_that_became_the_config_in_use_is_refused(kit: Trying) -> None:
    kit.append(override(kit.candidate, kit.active))
    kit.set_setting("max_steps", 1)
    assert draft_id(kit) == kit.candidate
    assert refused(kit).startswith("Your draft changes 0 things.")


def test_a_draft_that_was_a_candidate_of_another_config_is_refused(
    kit: Trying,
) -> None:
    other = kit.settings.with_name("other.toml")
    text = kit.settings.read_text()
    old = next(line for line in text.splitlines() if line.startswith("max_steps ="))
    other.write_text(text.replace(old, "max_steps = 2"))
    kit.append(override(kit.put(other), kit.active))
    # The draft is the kit's candidate, made from the config no longer in use.
    kit.set_setting("max_steps", 1)
    assert refused(kit) == (
        f"Your draft was candidate {kit.candidate[:12]} of another config, and a"
        " config is a candidate once. Change it, or use lamplighter config use.\n"
    )


def test_a_draft_that_left_out_a_file_of_your_folder_is_refused(
    kit: Trying, tmp_path: Path
) -> None:
    own = tmp_path / "own"
    skill = own / "skills" / "read-first" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    # A header whose name is not its folder's: the reading leaves it out.
    skill.write_text(SKILL.replace("name: read-first", "name: another-name"))
    text = kit.settings.read_text()
    line = next(line for line in text.splitlines() if line.startswith("own_dir ="))
    kit.settings.write_text(text.replace(line, f'own_dir = "{own}"'))
    said = refused(kit)
    assert said.startswith(
        "Your draft leaves out what your folder holds. Fix it first:\n"
    )
    assert "read-first" in said


def test_a_draft_while_a_candidate_is_in_rollout_stores_nothing(kit: Trying) -> None:
    kit.append(candidate(THIRD, kit.active), gate_passed(THIRD, kit.active))
    kit.set_setting("max_steps", 2)
    assert refused(kit) == (
        f"Candidate {THIRD[:12]} is in rollout. Withdraw it first.\n"
    )


def test_a_draft_with_no_reason_is_refused(kit: Trying) -> None:
    kit.set_setting("max_steps", 2)
    rows = kit.rows()
    assert asyncio.run(try_draft(kit.parts(), TYPE, "  ")) == 1
    assert kit.said() == "Say why with --reason.\n"
    assert kit.rows() == rows


def test_the_replaced_text_is_the_old_configs_main_file() -> None:
    old = {
        "AGENTS.md": "a",
        "settings/run.json": "{}",
        "skills/read-first/SKILL.md": "s",
        "skills/read-first/notes.md": "n",
        "tools/read_file.md": "t",
    }

    def sha(text: str) -> str:
        return hashlib.sha256(text.encode()).hexdigest()

    # A change to a skill's reference file replaces the skill's SKILL.md.
    assert replaced_sha256(old, "skill", "read-first") == sha("s")
    assert replaced_sha256(old, "tool_description", "read_file") == sha("t")
    assert replaced_sha256(old, "instructions", "AGENTS.md") == sha("a")
    assert replaced_sha256(old, "settings", "run") == sha("{}")
    # A new file replaces nothing.
    assert replaced_sha256(old, "skill", "new-one") is None
    assert replaced_sha256(old, "tool_description", "run_command") is None
    assert replaced_sha256({}, "instructions", "AGENTS.md") is None


def test_a_removed_file_and_a_like_named_table_are_their_own_surfaces() -> None:
    old = {
        "settings/tools.json": "{}",
        "skills/read-first/SKILL.md": "s",
        "tools/read_file.md": "t",
    }
    removed = {k: v for k, v in old.items() if k != "tools/read_file.md"}
    assert changed_surfaces(old, removed) == {("tool_description", "read_file")}
    table = {**old, "settings/tools.json": "{ }"}
    assert changed_surfaces(old, table) == {("settings", "tools")}
    no_skill = {k: v for k, v in old.items() if not k.startswith("skills/")}
    assert changed_surfaces(old, no_skill) == {("skill", "read-first")}


def test_a_draft_at_another_revision_than_the_service_s_stores_nothing(
    kit: Trying,
) -> None:
    kit.service_at = lambda: "9" * 40
    kit.set_setting("max_steps", 2)
    rows, configs = kit.rows(), stored(kit)
    assert drafted(kit) == 1
    assert kit.said().startswith("The bench must run at the service's code revision.")
    assert (kit.rows(), stored(kit)) == (rows, configs)
