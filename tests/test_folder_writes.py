"""The loop's writes into your own folder after a promotion or a revert."""

import asyncio
import errno
import os
import shutil
import stat
from pathlib import Path

import pytest

from lamplighter.adapters import CountingIds
from lamplighter.adapters.in_memory import InMemoryConfigStore
from lamplighter.app.config import load_config
from lamplighter.app.config_record import config_record, refused_config
from lamplighter.app.folder_writes import (
    FolderWrites,
    draft_differs,
    owed_writes,
    write_own_file,
    writes_done_file,
)
from lamplighter.ports import (
    Failure,
    JsonObject,
    RolloutRow,
    Surface,
    config_record_id,
)
from tests.config_kit import SKILL, changed, made_up_record, settings_file, with_skill
from tests.rollout_kit import (
    candidate,
    override,
    report,
    reverted,
    whole_rollout,
)
from tests.settings_text import GOOD
from tests.test_config_commands import Commands

SKILL_FILE = "skills/read-first/SKILL.md"
NEW_SKILL = SKILL.replace("Read the whole", "Read every line", 1)
NOTES_FILE = "skills/read-first/references/notes.md"
TOOL_FILE = "tools/read_file.md"
TOOL_TEXT = "Read a made-up file, up to its end.\n"


class Own:
    """Your own folder with the made-up skill, and a store with configs built on it.

    `old` holds the skill as your folder has it, `new` the skill changed.
    """

    def __init__(self, tmp_path: Path) -> None:
        store = tmp_path / "store"
        text = GOOD.replace('dir = "~/.lamplighter"', f'dir = "{store}"', 1)
        self.settings = settings_file(tmp_path, text)
        self.own = tmp_path / "own"
        self.base = made_up_record(tmp_path, text)
        self.configs = InMemoryConfigStore(refused_config)
        self.ids = CountingIds("tmp")
        # Where the rollout ledger's file would have made the folder.
        self.done_file = writes_done_file(str(store))
        self.done_file.parent.mkdir(parents=True)
        self.put_file(SKILL_FILE, SKILL)
        self.old = self.stored(with_skill(self.base))
        self.new = self.stored(with_skill(self.base, text=NEW_SKILL))

    def stored(self, record: JsonObject) -> str:
        found = asyncio.run(self.configs.put(record))
        assert isinstance(found, str), found
        return found

    def put_file(self, name: str, text: str) -> None:
        path = self.own / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def text(self, name: str) -> str | None:
        path = self.own / name
        return path.read_text() if path.exists() else None

    def writes(self, rows: list[RolloutRow]) -> FolderWrites:
        found = asyncio.run(
            owed_writes(rows, self.configs, self.own, self.done_file, self.ids)
        )
        assert not isinstance(found, Failure), found
        return found

    def unmarked(self) -> None:
        """Forget that the last row's writes were done, as a kill before the mark."""
        self.done_file.unlink()

    def leftovers(self) -> list[str]:
        """Every file of your folder whose name says it is a temporary one."""
        return sorted(p.name for p in self.own.rglob("*") if p.name.endswith(".tmp"))


@pytest.fixture
def own(tmp_path: Path) -> Own:
    return Own(tmp_path)


def test_a_promotion_writes_the_candidates_skill_once(own: Own) -> None:
    rows = whole_rollout(own.new, own.old)
    assert own.writes(rows) == FolderWrites(
        (f"Wrote {SKILL_FILE} in your folder.",), ()
    )
    assert own.text(SKILL_FILE) == NEW_SKILL
    assert stat.S_IMODE((own.own / SKILL_FILE).stat().st_mode) == 0o600
    assert own.leftovers() == []
    # The draft is the config in use now, so a second look writes nothing.
    assert config_record_id(config_record(load_config(own.settings))) == own.new
    assert own.writes(rows) == FolderWrites((), ())


def test_a_copy_you_changed_is_left_as_it_is(own: Own) -> None:
    own.put_file(SKILL_FILE, SKILL + "Your own line.\n")
    assert own.writes(whole_rollout(own.new, own.old)) == FolderWrites(
        (f"Your copy of {SKILL_FILE} differs from both, so it was left as it is.",),
        (),
    )
    assert own.text(SKILL_FILE) == SKILL + "Your own line.\n"


def test_a_copy_you_took_away_is_not_written_again(own: Own) -> None:
    (own.own / SKILL_FILE).unlink()
    assert own.writes(whole_rollout(own.new, own.old)) == FolderWrites(
        (f"Your folder has no {SKILL_FILE} now, so none was written.",), ()
    )
    assert own.text(SKILL_FILE) is None


def test_a_new_skill_gets_a_folder_of_its_own(own: Own) -> None:
    (own.own / SKILL_FILE).unlink()
    (own.own / "skills" / "read-first").rmdir()
    active = own.stored(own.base)
    rows = whole_rollout(own.old, active)
    assert own.writes(rows).done == (f"Wrote {SKILL_FILE} in your folder.",)
    assert own.text(SKILL_FILE) == SKILL
    folder = own.own / "skills" / "read-first"
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700


def test_a_promotion_makes_your_folder_when_it_is_not_there(own: Own) -> None:
    # A folder that is not there is read as empty, so the config in use
    # holds no skill until the promotion writes one.
    shutil.rmtree(own.own)
    active = own.stored(own.base)
    rows = whole_rollout(own.old, active)
    assert own.writes(rows) == FolderWrites(
        (f"Wrote {SKILL_FILE} in your folder.",), ()
    )
    assert own.text(SKILL_FILE) == SKILL
    assert stat.S_IMODE(own.own.stat().st_mode) == 0o700
    assert own.writes(rows) == FolderWrites((), ())


def test_the_folders_above_yours_are_made_too_private_to_you(
    own: Own, tmp_path: Path
) -> None:
    above = tmp_path / "home" / ".config"
    wrote = write_own_file(above / "own", SKILL_FILE, None, SKILL, own.ids)
    assert wrote == f"Wrote {SKILL_FILE} in your folder."
    assert (above / "own" / SKILL_FILE).read_text() == SKILL
    assert stat.S_IMODE(above.stat().st_mode) == 0o700
    # One that is there keeps the mode you gave it.
    shutil.rmtree(above / "own")
    above.chmod(0o755)
    write_own_file(above / "own", SKILL_FILE, None, SKILL, own.ids)
    assert stat.S_IMODE(above.stat().st_mode) == 0o755


def test_with_no_folder_of_yours_only_a_new_file_makes_it(own: Own) -> None:
    rows = whole_rollout(own.new, own.old)
    shutil.rmtree(own.own)
    # A changed skill has no copy to write over.
    assert own.writes(rows) == FolderWrites(
        (f"Your folder has no {SKILL_FILE} now, so none was written.",), ()
    )
    assert not own.own.exists()
    # A revert that takes a new skill away has nothing to take.
    active = own.stored(own.base)
    gone = [*whole_rollout(own.old, active), reverted(active, own.old)]
    assert own.writes(gone) == FolderWrites((), ())
    assert not own.own.exists()


def test_a_revert_of_a_promotion_puts_the_old_text_back(own: Own) -> None:
    rows = whole_rollout(own.new, own.old)
    own.writes(rows)
    back = [*rows, reverted(own.old, own.new)]
    assert own.writes(back).done == (f"Wrote {SKILL_FILE} in your folder.",)
    assert own.text(SKILL_FILE) == SKILL


def test_a_revert_of_a_new_skill_takes_its_folder_away(own: Own) -> None:
    (own.own / SKILL_FILE).unlink()
    (own.own / "skills" / "read-first").rmdir()
    active = own.stored(own.base)
    rows = whole_rollout(own.old, active)
    own.writes(rows)
    back = [*rows, reverted(active, own.old)]
    assert own.writes(back).done == (f"Removed {SKILL_FILE} from your folder.",)
    assert not (own.own / "skills" / "read-first").exists()
    assert (own.own / "skills").is_dir()


def test_every_changed_file_of_the_skill_is_written(own: Own) -> None:
    with_notes = changed(
        with_skill(own.base, text=NEW_SKILL),
        "skills",
        "read-first",
        "files",
        "references/notes.md",
        to="Made-up notes.\n",
    )
    noted = own.stored(with_notes)
    assert sorted(own.writes(whole_rollout(noted, own.old)).done) == [
        f"Wrote {SKILL_FILE} in your folder.",
        f"Wrote {NOTES_FILE} in your folder.",
    ]
    assert own.text(NOTES_FILE) == "Made-up notes.\n"


def test_a_tool_description_is_written(own: Own) -> None:
    described = changed(
        with_skill(own.base), "tool_descriptions", to={"read_file": TOOL_TEXT}
    )
    config = own.stored(described)
    rows = whole_rollout(config, own.old)
    rows[1] = candidate(config, own.old, "tool_description", "read_file")
    assert own.writes(rows).done == (f"Wrote {TOOL_FILE} in your folder.",)
    assert own.text(TOOL_FILE) == TOOL_TEXT


def test_instructions_and_settings_are_never_written(own: Own) -> None:
    changes: list[tuple[Surface, str, JsonObject]] = [
        ("instructions", "AGENTS.md", changed(own.base, "instructions", to="Made.\n")),
        ("settings", "run", changed(own.base, "settings", "run", "max_steps", to=2)),
    ]
    for surface, target, config in changes:
        made = own.stored(with_skill(config))
        rows = whole_rollout(made, own.old)
        rows[1] = candidate(made, own.old, surface, target)
        assert own.writes(rows) == FolderWrites((), ())
    assert own.text("AGENTS.md") is None
    assert not (own.own / "settings").exists()


def test_your_own_config_use_writes_nothing(own: Own) -> None:
    # Even of a config that is a candidate too: what you put in use by
    # hand came from your folder.
    rows: list[RolloutRow] = [
        override(own.old, None),
        candidate(own.new, own.old),
        override(own.new, own.old),
    ]
    assert own.writes(rows) == FolderWrites((), ())
    assert own.writes([*rows, reverted(own.old, own.new)]) == FolderWrites((), ())
    assert own.text(SKILL_FILE) == SKILL


def test_a_revert_of_a_revert_writes_nothing(own: Own) -> None:
    rows = whole_rollout(own.new, own.old)
    own.writes(rows)
    there = [*rows, reverted(own.old, own.new)]
    own.writes(there)
    assert own.writes([*there, reverted(own.new, own.old)]) == FolderWrites((), ())
    assert own.text(SKILL_FILE) == SKILL


def test_an_override_that_promotes_a_candidate_writes_it(own: Own) -> None:
    rows: list[RolloutRow] = [
        override(own.old, None),
        candidate(own.new, own.old),
        override(own.new, own.old, candidate=own.new),
    ]
    assert own.writes(rows).done == (f"Wrote {SKILL_FILE} in your folder.",)


def test_a_link_in_the_way_is_never_followed(own: Own, tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "SKILL.md").write_text(SKILL)
    folder = own.own / "skills" / "read-first"
    (folder / "SKILL.md").unlink()
    folder.rmdir()
    folder.symlink_to(elsewhere)
    assert own.writes(whole_rollout(own.new, own.old)).done == (
        f"Your copy of {SKILL_FILE} is in read-first, which is a symbolic link,"
        " which is never followed, so it was left as it is.",
    )
    (elsewhere / "SKILL.md").unlink()
    folder.unlink()
    folder.mkdir()
    (folder / "SKILL.md").symlink_to(elsewhere / "SKILL.md")
    (elsewhere / "SKILL.md").write_text(SKILL)
    assert own.writes(whole_rollout(own.new, own.old)).done == (
        f"Your copy of {SKILL_FILE} is a symbolic link, which is never followed,"
        " so it was left as it is.",
    )
    assert (elsewhere / "SKILL.md").read_text() == SKILL


def test_a_folder_that_cannot_be_written_is_said_and_tried_again(own: Own) -> None:
    rows = whole_rollout(own.new, own.old)
    (own.own / SKILL_FILE).unlink()
    (own.own / "skills" / "read-first").rmdir()
    (own.own / "skills").rmdir()
    # A file where the skills folder would be made, so the folder cannot be.
    (own.own / "skills").write_text("in the way")
    found = own.writes(rows)
    assert found.done == (
        f"Your copy of {SKILL_FILE} is in skills, which is not a folder, so it"
        " was left as it is.",
    )
    own.unmarked()
    # A new skill for a folder that cannot be made, as a file is where the
    # folder above it would be. Nothing is marked done, so it is tried again.
    new_skill = whole_rollout(own.old, own.stored(own.base))
    above = own.own.parent / "in-the-way"
    above.write_text("a file")
    nowhere = above / "own"
    failed = asyncio.run(
        owed_writes(new_skill, own.configs, nowhere, own.done_file, own.ids)
    )
    assert not isinstance(failed, Failure), failed
    assert failed.done == ()
    assert failed.failed == (
        f"{SKILL_FILE} could not be written in your folder: Not a"
        " directory. The next lamplighter command tries again.",
    )
    assert not own.done_file.exists()


def test_your_draft_is_said_to_differ_from_the_config_in_use(own: Own) -> None:
    assert draft_differs(own.settings, with_skill(own.base)) is None
    assert draft_differs(own.settings, with_skill(own.base, text=NEW_SKILL)) == (
        "Your draft differs from the config in use in 1 places. See lamplighter"
        " config status."
    )


def test_the_next_command_does_a_write_a_kill_left(tmp_path: Path) -> None:
    commands = Commands(tmp_path)
    own = tmp_path / "own"
    (own / "skills" / "read-first").mkdir(parents=True)
    (own / SKILL_FILE).write_text(SKILL)
    old = commands.stored(with_skill(made_up_record(tmp_path)))
    new = commands.stored(with_skill(made_up_record(tmp_path), text=NEW_SKILL))
    # The promotion's row landed and the command was killed before it wrote.
    commands.add(*whole_rollout(new, old))
    assert commands.run("status") == 0
    assert (own / SKILL_FILE).read_text() == NEW_SKILL
    out = commands.out.getvalue()
    assert out.startswith(f"Wrote {SKILL_FILE} in your folder.\n")
    assert f"Your draft: {new}.\n" in out


def test_a_store_that_cannot_be_read_stops_the_writes(own: Own) -> None:
    rows = whole_rollout(own.new, own.old)
    empty = InMemoryConfigStore(refused_config)
    found = asyncio.run(owed_writes(rows, empty, own.own, own.done_file, own.ids))
    assert isinstance(found, Failure)
    assert own.text(SKILL_FILE) == SKILL


def test_a_report_row_after_the_promotion_changes_nothing(own: Own) -> None:
    # Only a row that makes a config active is looked back to.
    rows = [*whole_rollout(own.new, own.old), report(own.new, "share")]
    assert own.writes(rows).done == (f"Wrote {SKILL_FILE} in your folder.",)


def test_rows_with_no_config_made_active_write_nothing(own: Own) -> None:
    assert own.writes([]) == FolderWrites((), ())
    assert own.writes([candidate(own.new, own.old)]) == FolderWrites((), ())


def test_a_config_command_stops_when_the_owed_writes_cannot_be_read(
    tmp_path: Path,
) -> None:
    commands = Commands(tmp_path)
    old = commands.stored(with_skill(made_up_record(tmp_path)))
    # The promoted config is not in the store, so its text cannot be read.
    commands.add(*whole_rollout("f" * 64, old))
    assert commands.run("show", old[:8]) == 1
    assert "f" * 8 in commands.errors.getvalue()
    assert commands.out.getvalue() == ""


def test_a_second_revert_puts_back_the_change_of_the_first_promotion(
    own: Own,
) -> None:
    third = own.stored(with_skill(own.base, text=NEW_SKILL + "A third line.\n"))
    # Promoted from the old config to the new, then from the new to a third.
    first = whole_rollout(own.new, own.old)
    own.writes(first)
    rows = [*first, *whole_rollout(third, own.new)[1:]]
    own.writes(rows)
    assert own.text(SKILL_FILE) == NEW_SKILL + "A third line.\n"
    back = [*rows, reverted(own.new, third)]
    own.writes(back)
    assert own.text(SKILL_FILE) == NEW_SKILL
    # The new config was made active again by a revert, and first by a
    # promotion, so going back from it is the loop's to write too.
    assert own.writes([*back, reverted(own.old, own.new)]).done == (
        f"Wrote {SKILL_FILE} in your folder.",
    )
    assert own.text(SKILL_FILE) == SKILL


def test_a_file_you_put_back_by_hand_is_not_written_again(own: Own) -> None:
    rows = whole_rollout(own.new, own.old)
    own.writes(rows)
    own.put_file(SKILL_FILE, SKILL)
    assert own.writes(rows) == FolderWrites((), ())
    assert own.text(SKILL_FILE) == SKILL


def test_a_kill_before_the_mark_leaves_the_writes_to_be_found_done(own: Own) -> None:
    rows = whole_rollout(own.new, own.old)
    own.writes(rows)
    own.unmarked()
    assert own.writes(rows) == FolderWrites((), ())
    assert own.done_file.read_text() == rows[-1].row_id


def test_a_copy_that_starts_with_the_old_text_and_goes_on_differs(
    own: Own,
) -> None:
    rows = whole_rollout(own.new, own.old)
    own.writes(rows)
    # Going back from the new text, which is the longer of the two.
    own.put_file(SKILL_FILE, NEW_SKILL + "Your own line.\n")
    assert own.writes([*rows, reverted(own.old, own.new)]).done == (
        f"Your copy of {SKILL_FILE} differs from both, so it was left as it is.",
    )
    assert own.text(SKILL_FILE) == NEW_SKILL + "Your own line.\n"


def test_a_revert_takes_away_a_reference_and_its_folder(own: Own) -> None:
    noted = own.stored(
        changed(
            with_skill(own.base),
            "skills",
            "read-first",
            "files",
            "references/notes.md",
            to="Made-up notes.\n",
        )
    )
    rows = whole_rollout(noted, own.old)
    own.writes(rows)
    assert own.text(NOTES_FILE) == "Made-up notes.\n"
    assert own.writes([*rows, reverted(own.old, noted)]).done == (
        f"Removed {NOTES_FILE} from your folder.",
    )
    assert not (own.own / "skills" / "read-first" / "references").exists()
    assert own.text(SKILL_FILE) == SKILL


def test_a_folder_holding_a_file_of_yours_is_left(own: Own) -> None:
    (own.own / SKILL_FILE).unlink()
    (own.own / "skills" / "read-first").rmdir()
    active = own.stored(own.base)
    rows = whole_rollout(own.old, active)
    own.writes(rows)
    own.put_file("skills/read-first/.DS_Store", "made-up")
    assert own.writes([*rows, reverted(active, own.old)]).done == (
        "Your folder still has skills/read-first, holding .DS_Store, so it was left.",
    )
    assert own.text(SKILL_FILE) is None
    assert own.text("skills/read-first/.DS_Store") == "made-up"


def test_a_removal_cut_short_takes_the_folder_away_next_time(own: Own) -> None:
    (own.own / SKILL_FILE).unlink()
    (own.own / "skills" / "read-first").rmdir()
    active = own.stored(own.base)
    rows = whole_rollout(own.old, active)
    own.writes(rows)
    # The file went and the command was killed before its folder did.
    (own.own / SKILL_FILE).unlink()
    assert own.writes([*rows, reverted(active, own.old)]) == FolderWrites((), ())
    assert not (own.own / "skills" / "read-first").exists()


def test_a_failed_rename_leaves_no_temporary_file(
    own: Own, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_rename(*args: object, **kwargs: object) -> None:
        raise OSError(errno.EIO, "Made-up input/output error")

    monkeypatch.setattr(os, "rename", no_rename)
    found = own.writes(whole_rollout(own.new, own.old))
    assert found.failed == (
        f"{SKILL_FILE} could not be written in your folder: Made-up input/output"
        " error. The next lamplighter command tries again.",
    )
    assert own.leftovers() == []
    assert own.text(SKILL_FILE) == SKILL
    assert not own.done_file.exists()
