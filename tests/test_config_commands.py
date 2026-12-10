"""The `config` commands: status, use on your yes, show and diff."""

import argparse
import asyncio
import dataclasses
import io
import os
import threading
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from lamplighter.adapters import CountingIds
from lamplighter.adapters.in_memory import InMemoryConfigStore, InMemoryRolloutLedger
from lamplighter.app.active_config import NO_CONFIG
from lamplighter.app.config import read_place
from lamplighter.app.config_commands import (
    NEEDS_TERMINAL,
    QUESTION,
    ConfigParts,
    add_config_parts,
    config_command,
)
from lamplighter.app.config_files import changed_files, config_files, files_diff
from lamplighter.app.config_record import refused_config
from lamplighter.ports import (
    ConfigStore,
    Failure,
    JsonObject,
    OverrideRow,
    RolloutRow,
    config_record_id,
)
from tests.config_kit import (
    SKILL,
    changed,
    file_store,
    made_up_record,
    settings_file,
    with_skill,
)
from tests.fake_clock import FakeClock
from tests.rollout_kit import (
    candidate,
    gate_passed,
    override,
    reverted,
    whole_rollout,
)
from tests.settings_text import GOOD

REVISION = "a" * 40


class Commands:
    """The commands on stores in memory, a made-up draft and typed answers."""

    def __init__(
        self,
        tmp_path: Path,
        text: str = GOOD,
        typed: str | None = "yes",
        configs: ConfigStore | None = None,
    ) -> None:
        self.settings = settings_file(tmp_path, text)
        self.ledger = InMemoryRolloutLedger()
        self.configs = configs or InMemoryConfigStore(refused_config)
        self.clock = FakeClock()
        self.out = io.StringIO()
        self.errors = io.StringIO()
        self.asked: list[str] = []
        self.typed = typed

    def ask(self, question: str) -> str | None:
        self.asked.append(question)
        return self.typed

    def parts(self, ask: Callable[[str], str | None] | None = None) -> ConfigParts:
        return ConfigParts(
            settings=self.settings,
            own_dir=Path(read_place(self.settings).own_dir),
            writes_done=self.settings.parent / "folder_written",
            configs=self.configs,
            rollout=self.ledger,
            clock=self.clock,
            ids=CountingIds("row"),
            revision=REVISION,
            ask=ask or self.ask,
            out=self.out,
            errors=self.errors,
        )

    def run(self, *words: str, terminal: bool = True) -> int:
        parser = argparse.ArgumentParser()
        add_config_parts(parser)
        args = parser.parse_args(words)
        parts = self.parts() if terminal else _without_terminal(self.parts())
        return asyncio.run(config_command(args, parts))

    def stored(self, record: JsonObject) -> str:
        found = asyncio.run(self.configs.put(record))
        assert isinstance(found, str), found
        return found

    def rows(self) -> list[RolloutRow]:
        found = asyncio.run(self.ledger.rows())
        assert not isinstance(found, Failure)
        return list(found)

    def add(self, *rows: RolloutRow) -> None:
        for row in rows:
            assert asyncio.run(self.ledger.append(row)) is None

    def draft(self) -> JsonObject:
        return made_up_record(self.settings.parent.parent, GOOD)


def _without_terminal(parts: ConfigParts) -> ConfigParts:
    return dataclasses.replace(parts, ask=None)


# The files of a config.
def test_a_config_is_shown_as_the_files_your_folder_and_settings_hold(
    tmp_path: Path,
) -> None:
    record = with_skill(made_up_record(tmp_path))
    record = changed(record, "instructions", to="Made-up standing words.\n")
    record = changed(record, "tool_descriptions", to={"shell": "Run it.\n"})
    files = config_files(record)
    assert [name for name in files if not name.startswith("settings/")] == [
        "AGENTS.md",
        "skills/read-first/SKILL.md",
        "tools/shell.md",
    ]
    assert files["skills/read-first/SKILL.md"] == SKILL
    assert {name for name in files if name.startswith("settings/")} == {
        f"settings/{table}.json"
        for table in ("context", "memory", "models", "policy", "routes", "run", "tools")
    }
    assert '"max_steps": 40' in files["settings/run.json"]


def test_a_diff_names_each_side_and_shows_a_file_one_side_lacks(
    tmp_path: Path,
) -> None:
    old = config_files(made_up_record(tmp_path))
    new = config_files(
        changed(
            with_skill(made_up_record(tmp_path)), "settings", "run", "max_steps", to=9
        )
    )
    assert changed_files(old, new) == [
        "settings/run.json",
        "skills/read-first/SKILL.md",
    ]
    diff = files_diff("aaaaaaaa", old, "draft", new)
    assert "--- aaaaaaaa/settings/run.json\n+++ draft/settings/run.json\n" in diff
    assert '-  "max_steps": 40,\n+  "max_steps": 9,\n' in diff
    assert "+name: read-first\n" in diff
    assert files_diff("a", old, "b", old) == ""


def test_a_last_line_with_no_newline_does_not_run_into_the_next_file(
    tmp_path: Path,
) -> None:
    base = made_up_record(tmp_path)
    old = config_files(changed(base, "instructions", to="One line"))
    new = config_files(changed(with_skill(base), "instructions", to="Two"))
    diff = files_diff("a", old, "b", new)
    assert "+Two\n\\ No newline at end of file\n--- a/skills/" in diff


# config use.
def test_use_shows_the_draft_and_on_a_yes_makes_it_active(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    assert commands.run("use") == 0
    draft_id = config_record_id(commands.draft())
    assert commands.asked == [QUESTION]
    out = commands.out.getvalue()
    assert "--- none/settings/run.json\n+++ draft/settings/run.json\n" in out
    assert out.endswith(f"Config {draft_id} is in use.\n")
    [row] = commands.rows()
    assert isinstance(row, OverrideRow)
    assert (row.by, row.code_revision, row.at) == (
        "you",
        REVISION,
        "2026-11-26T07:35:12.345Z",
    )
    body = row.body
    assert (body.config, body.previous, body.candidate) == (draft_id, None, None)
    assert (body.reason, body.unmeasured, body.approved_by.kind) == (
        "Your draft.",
        False,
        "you",
    )
    got = asyncio.run(commands.configs.get(draft_id))
    assert got == commands.draft()


def test_use_replaces_the_active_config_and_says_why(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    old = commands.stored(with_skill(commands.draft()))
    commands.add(override(old, None))
    assert commands.run("use", "--reason", "Made-up reason to go back.") == 0
    [_, row] = commands.rows()
    assert isinstance(row, OverrideRow)
    assert row.body.previous == old
    assert row.body.reason == "Made-up reason to go back."
    out = commands.out.getvalue()
    assert f"--- {old[:8]}/skills/read-first/SKILL.md\n" in out
    assert "+++ draft/skills/read-first/SKILL.md\n" in out


@pytest.mark.parametrize("typed", [None, "no", "yes please", "ye"])
def test_use_without_a_plain_yes_changes_nothing(
    tmp_path: Path, typed: str | None
) -> None:
    commands = Commands(tmp_path, typed=typed)
    assert commands.run("use") == 1
    assert commands.out.getvalue().endswith("Nothing was changed.\n")
    assert commands.rows() == []
    assert asyncio.run(commands.configs.ids()) == ()


def test_use_needs_a_terminal(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    assert commands.run("use", terminal=False) == 1
    assert commands.errors.getvalue() == NEEDS_TERMINAL + "\n"
    assert commands.rows() == []


def test_use_of_the_active_config_writes_nothing(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    commands.add(override(commands.stored(commands.draft()), None))
    assert commands.run("use") == 0
    assert commands.out.getvalue() == "Your draft is the config in use.\n"
    assert commands.asked == []
    assert len(commands.rows()) == 1


def test_use_of_a_draft_that_does_not_load_says_why(tmp_path: Path) -> None:
    commands = Commands(tmp_path, GOOD.replace("[run]\n", "[run]\nmade_up = 1\n"))
    assert commands.run("use") == 1
    assert commands.errors.getvalue().startswith("Your draft does not load: ")
    assert "RunSettings needs exactly the fields" in commands.errors.getvalue()
    assert commands.asked == []


def test_use_of_a_draft_a_record_may_not_hold_is_refused_before_it_asks(
    tmp_path: Path,
) -> None:
    moving = GOOD.replace('model = "made-up-1"', 'model = "made-up-latest"')
    assert moving != GOOD
    commands = Commands(tmp_path, moving)
    assert commands.run("use") == 1
    assert "The config is refused" in commands.errors.getvalue()
    assert commands.asked == []
    assert commands.rows() == []


def test_use_after_another_config_was_made_active_is_refused(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    other = commands.stored(with_skill(commands.draft()))

    def meanwhile(question: str) -> str:
        # Another command makes a config active while you read the diff.
        other_command = threading.Thread(
            target=commands.add, args=(override(other, None),)
        )
        other_command.start()
        other_command.join()
        return "yes"

    parser = argparse.ArgumentParser()
    add_config_parts(parser)
    parts = commands.parts(meanwhile)
    assert asyncio.run(config_command(parser.parse_args(["use"]), parts)) == 1
    assert "is active" in commands.errors.getvalue()
    assert [
        row.body.config for row in commands.rows() if isinstance(row, OverrideRow)
    ] == [other]


def test_use_says_what_reading_your_folder_left_out(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    own = tmp_path / "own" / "tools"
    own.mkdir(parents=True)
    (own / "made_up_tool.md").write_text("No such tool.\n")
    assert commands.run("use") == 0
    assert "made_up_tool" in commands.errors.getvalue()


# config status.
def test_status_with_no_config_in_use(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    assert commands.run("status") == 0
    draft_id = config_record_id(commands.draft())
    assert commands.out.getvalue() == (
        f"{NO_CONFIG}\nYour draft: {draft_id}.\nNo candidate is in rollout.\n"
    )


def test_status_names_the_row_that_made_the_config_active_and_what_differs(
    tmp_path: Path,
) -> None:
    commands = Commands(tmp_path)
    active = commands.stored(with_skill(commands.draft()))
    row = override(active, None)
    commands.add(row)
    assert commands.run("status") == 0
    draft_id = config_record_id(commands.draft())
    assert commands.out.getvalue() == (
        f"In use: {active}, since {row.at}, by the override row {row.row_id}.\n"
        f"Your draft: {draft_id}.\n"
        "Your draft differs from it in:\n"
        "  skills/read-first/SKILL.md\n"
        "No candidate is in rollout.\n"
    )


def test_status_names_the_last_row_that_made_a_config_active(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    first = commands.stored(with_skill(commands.draft()))
    second = commands.stored(commands.draft())
    later = override(second, first)
    commands.add(override(first, None), later, candidate(first, second))
    assert commands.run("status") == 0
    assert commands.out.getvalue().startswith(
        f"In use: {second}, since {later.at}, by the override row {later.row_id}.\n"
    )


def test_status_names_the_candidate_in_rollout_and_its_stage(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    active = commands.stored(commands.draft())
    other = config_record_id(with_skill(commands.draft()))
    commands.add(
        override(active, None), candidate(other, active), gate_passed(other, active)
    )
    assert commands.run("status") == 0
    out = commands.out.getvalue()
    assert "Your draft is the config in use.\n" in out
    assert out.endswith(f"In rollout: {other}, at gate_passed.\n")


def test_status_of_a_draft_that_does_not_load_says_why(tmp_path: Path) -> None:
    commands = Commands(tmp_path, GOOD.replace("[run]\n", "[run]\nmade_up = 1\n"))
    assert commands.run("status") == 0
    assert "Your draft does not load: " in commands.out.getvalue()


def test_status_removes_cut_writes_older_than_a_day(tmp_path: Path) -> None:
    folder = tmp_path / "configs"
    commands = Commands(tmp_path, configs=file_store(folder))
    commands.stored(commands.draft())
    now = commands.clock.now().timestamp()
    old = folder / "cut-old.json.k1-0001.tmp"
    young = folder / "cut-young.json.k1-0002.tmp"
    for path, age in (
        (old, timedelta(days=1, seconds=1)),
        (young, timedelta(hours=23)),
    ):
        path.write_bytes(b"{")
        moment = now - age.total_seconds()
        os.utime(path, (moment, moment))
    assert commands.run("status") == 0
    assert commands.out.getvalue().endswith("Removed 1 files that cut writes left.\n")
    assert not old.exists() and young.exists()


def test_status_names_a_promotion_and_a_revert_as_what_made_a_config_active(
    tmp_path: Path,
) -> None:
    commands = Commands(tmp_path)
    first = commands.stored(commands.draft())
    second = commands.stored(with_skill(commands.draft()))
    rows = whole_rollout(second, first)
    commands.add(*rows)
    assert commands.run("status") == 0
    made_active = rows[-1]
    # The promotion's skill goes into your folder first, which the command
    # makes, as it was not there.
    assert commands.out.getvalue().startswith(
        "Wrote skills/read-first/SKILL.md in your folder.\n"
        f"In use: {second}, since {made_active.at}, by the promoted row"
        f" {made_active.row_id}.\n"
    )
    back = reverted(first, second)
    commands.add(back)
    commands.out = io.StringIO()
    assert commands.run("status") == 0
    assert commands.out.getvalue().startswith(
        "Removed skills/read-first/SKILL.md from your folder.\n"
        f"In use: {first}, since {back.at}, by the reverted row {back.row_id}.\n"
    )


def test_status_of_a_draft_a_record_may_not_hold_says_why(tmp_path: Path) -> None:
    moving = GOOD.replace('model = "made-up-1"', 'model = "made-up-latest"')
    commands = Commands(tmp_path, moving)
    assert commands.run("status") == 0
    out = commands.out.getvalue()
    assert "Your draft cannot be used: The config is refused" in out
    assert "Your draft: " not in out


def test_an_active_config_that_cannot_be_read_stops_status_and_use(
    tmp_path: Path,
) -> None:
    # Read as no active config, the whole draft would show as new.
    commands = Commands(tmp_path)
    commands.add(override(config_record_id(with_skill(commands.draft())), None))
    assert commands.run("status") == 1
    assert commands.run("use") == 1
    assert commands.out.getvalue() == ""
    assert commands.errors.getvalue().count("\n") == 2
    assert commands.asked == []
    assert len(commands.rows()) == 1


class _CutWritesFail(InMemoryConfigStore):
    """A store whose folder cannot be swept of what cut writes left."""

    async def remove_cut_writes(self, before: datetime) -> int | Failure:
        return Failure(
            kind="unavailable",
            effect="none",
            message="Made-up: the folder cannot be read.",
            source="made_up",
        )


def test_a_failed_sweep_of_cut_writes_is_said(tmp_path: Path) -> None:
    commands = Commands(tmp_path, configs=_CutWritesFail(refused_config))
    assert commands.run("status") == 1
    assert commands.errors.getvalue() == "Made-up: the folder cannot be read.\n"


def test_use_says_it_ends_the_rollout_before_it_asks(tmp_path: Path) -> None:
    commands = Commands(tmp_path, typed="no")
    active = commands.stored(with_skill(commands.draft()))
    other = config_record_id(changed(commands.draft(), "instructions", to="Hi.\n"))
    commands.add(
        override(active, None), candidate(other, active), gate_passed(other, active)
    )
    assert commands.run("use") == 1
    assert (
        f"This ends the rollout of {other}, at gate_passed, and puts it out of"
        " use.\n"
        "Nothing was changed.\n"
    ) in commands.out.getvalue()


# config show and diff.
def test_show_prints_the_active_config_by_default(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    active = commands.stored(with_skill(commands.draft()))
    commands.add(override(active, None))
    assert commands.run("show") == 0
    out = commands.out.getvalue()
    assert out.startswith(f"Config {active}\n\n== settings/context.json ==\n")
    assert f"\n== skills/read-first/SKILL.md ==\n{SKILL}" in out


def test_show_with_no_config_in_use_says_so(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    assert commands.run("show") == 1
    assert commands.errors.getvalue() == NO_CONFIG + "\n"


def test_a_config_is_named_by_a_start_of_its_id(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    one = commands.stored(commands.draft())
    commands.stored(with_skill(commands.draft()))
    assert commands.run("show", one[:8]) == 0
    assert commands.out.getvalue().startswith(f"Config {one}\n")


@pytest.mark.parametrize("named", ["", "abc", "0" * 64])
def test_a_name_of_no_stored_config_or_too_short_is_refused(
    tmp_path: Path, named: str
) -> None:
    commands = Commands(tmp_path)
    commands.stored(commands.draft())
    assert commands.run("show", named) == 1
    assert "names no stored config" in commands.errors.getvalue()


class _TwoIds(InMemoryConfigStore):
    """A store that lists two ids with one start, as two real ids may have."""

    async def ids(self) -> tuple[str, ...]:
        return ("ab" * 32, "abababab" + "c" * 56)


def test_a_start_shared_by_two_ids_is_refused(tmp_path: Path) -> None:
    commands = Commands(tmp_path, configs=_TwoIds(refused_config))
    assert commands.run("show", "abababab") == 1
    assert "names more than one stored config" in commands.errors.getvalue()
    assert commands.run("show", "ababababa") == 1
    assert commands.errors.getvalue().count("names more than one") == 1


def test_diff_prints_how_two_stored_configs_differ(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    one = commands.stored(commands.draft())
    two = commands.stored(with_skill(commands.draft()))
    assert commands.run("diff", one, two) == 0
    out = commands.out.getvalue()
    assert out.startswith(f"--- {one[:8]}/skills/read-first/SKILL.md\n")
    assert commands.run("diff", one, one) == 0
    assert commands.out.getvalue().endswith("The two configs are the same.\n")
